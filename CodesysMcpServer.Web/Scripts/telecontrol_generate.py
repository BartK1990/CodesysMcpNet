# -*- coding: utf-8 -*-
"""Check a CODESYS Telecontrol (IEC 60870-5-104 server) configuration and generate its PLC code.

Runs the configurator's plausibility check and then its own code generator, the same steps
as Check and Generate code in the IDE. The generator writes the "IEC60870 Server" folder,
GVSysTC, prgTC_Main and the SysTelecontrol task in the controller's application. Message boxes
the plug-in opens are recorded and dismissed so that headless CODESYS does not block.

The WAGO Telecontrol Configurator is a different product and is not supported here.
"""
from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application, object_name
from dialog_guard import DialogGuard
from telecontrol_model import TELECONTROL_SERVER_ASSEMBLY, assemblies, configuration

TASK_PREFIX = u"SysTelecontrol_Task"
GENERATED = (u"IEC60870 Server", u"GVSysTC", u"prgTC_Main")


def plausibility(model):
    """[(severity, text)] reported by the configurator's plausibility check."""
    import System
    found = assemblies()
    log = found["TelecontrolStore.Core.Basic"].GetType("Telecontrol.Core.Basic.Status.CStatusLogging")()
    messages = []

    def collect(*args):
        kind = str(args[0]) if args else u""
        severity = u"error" if u"ERROR" in kind.upper() else (u"warning" if u"WARN" in kind.upper() else u"information")
        texts = [a for a in args[1:] if isinstance(a, basestring_types()) and a.strip()]
        messages.append((severity, u" ".join(texts)))

    log.NewStatus += collect
    check = found[TELECONTROL_SERVER_ASSEMBLY].GetType(
        "Telecontrol.Core.IEC60870.Server.Data.Plausibility.CPlausibilityCheck")
    check.GetMethod("Check").Invoke(None, System.Array[System.Object]([model, log, False]))
    return messages


def basestring_types():
    try:
        return (str, unicode)  # noqa: F821 (IronPython 2.7)
    except NameError:
        return (str,)


def descendants(node, prefix):
    for child in node.get_children(False):
        path = prefix + object_name(child)
        yield child, path
        for item in descendants(child, path + u"/"):
            yield item


def telecontrol_tasks(controller, controller_path):
    return [(node, path) for node, path in descendants(controller, controller_path + u"/")
            if object_name(node).startswith(TASK_PREFIX) and u"/Task Configuration/" in path]


def generated_objects(controller, controller_path):
    result = []
    for node, path in descendants(controller, controller_path + u"/"):
        name = object_name(node)
        parent = path.rsplit(u"/", 2)
        if name in GENERATED or name.startswith(TASK_PREFIX) or \
                (len(parent) > 1 and parent[-2] == u"IEC60870 Server"):
            result.append(path)
    return sorted(result)


def handler(request):
    from System.Reflection import BindingFlags

    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    controller_path = mcp_io.require(request, "controllerPath")
    model, flavor = configuration(project, controller_path)
    if flavor != "codesys":
        raise ValueError("Code generation is available for the CODESYS Telecontrol configurator "
                         "(IEC 60870-5-104 server) only. For WAGO Telecontrol, use Generate code in the IDE.")
    controller = project.ResolveParent(controller_path)

    messages = plausibility(model)
    errors = [text for severity, text in messages if severity == u"error"]
    if errors:
        raise ValueError("The configuration check failed; no code was generated:\n- " + u"\n- ".join(errors))

    # The generator rejects a SysTelecontrol task that was created in an earlier CODESYS
    # process ("The object GUID ... is not valid"). It creates the task again from the
    # configured TaskInterval and TaskPriority, so remove the existing one first.
    recreated = []
    for task, path in telecontrol_tasks(controller, controller_path):
        task.remove()
        recreated.append(path)

    found = assemblies()
    generator_type = found["TelecontrolStore.Configurator.plugin"].GetType(
        "Telecontrol.Configurator.plugin.Data.Code.CGenerateCode")
    import System
    generator = System.Activator.CreateInstance(generator_type, True)
    create = generator_type.GetMethod("Create_IEC60870", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance)
    failure = None
    with DialogGuard() as guard:
        try:
            create.Invoke(generator, System.Array[System.Object]([model]))
        except Exception as ex:
            inner = getattr(ex, "InnerException", None)
            failure = mcp_io._describe(inner) if inner is not None else mcp_io._describe(ex)
    if failure or guard.messages:
        detail = u"\n".join(guard.messages + ([failure] if failure else []))
        # Discard what the generator left unsaved, including the removed task.
        project.Object.close()
        raise RuntimeError(u"Code generation failed:\n" + detail)

    project.Save()
    return {
        "controllerPath": controller_path,
        "generated": True,
        "saved": True,
        "objects": generated_objects(controller, controller_path),
        "recreatedTasks": recreated,
        "warnings": [text for severity, text in messages if severity == u"warning"],
    }


mcp_io.run(handler)
