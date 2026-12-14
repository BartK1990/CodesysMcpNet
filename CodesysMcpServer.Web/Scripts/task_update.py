# -*- coding: utf-8 -*-
"""
POST /tasks/update

Creates, changes or deletes a task of a Task Configuration: kind, priority, interval,
event, watchdog and the POUs it calls (replace the list, or add / remove single calls).
Saves the project and returns the task as task_config shows it.
"""

from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from mcp_io import log, require
from codesys_api import Application, resolve, object_name, _children, _flag, _same_name, _squash, _task_info

KINDS = {
    "cyclic": "Cyclic", "freewheeling": "Freewheeling", "event": "Event",
    "external": "ExternalEvent", "externalevent": "ExternalEvent", "status": "Status",
}


def _tasks(configuration):
    return [c for c in _children(configuration) if _flag(c, "is_task") or hasattr(c, "kind_of_task")]


def _pou_names(task):
    names = []
    for entry in task.pous:
        if isinstance(entry, tuple):
            entry = entry[0]
        names.append(_squash(str(entry)))
    return names


def _index_of(task, name):
    for index, existing in enumerate(_pou_names(task)):
        if _same_name(existing, name):
            return index
    return -1


def _remove_pou(task, name):
    index = _index_of(task, name)
    if index < 0:
        raise LookupError("Task '%s' does not call '%s'. It calls: %s" % (
            object_name(task), name, u", ".join(_pou_names(task)) or u"<nothing>"))
    count = len(_pou_names(task))
    # task.pous.remove() is a no-op on some engines (3.5.22 included); each call is also a
    # child object of the task, and removing that object works everywhere.
    calls = [c for c in _children(task) if _same_name(object_name(c), _pou_names(task)[index])]
    if calls:
        calls[0].remove()
    else:
        task.pous.remove(_pou_names(task)[index])
    if len(_pou_names(task)) < count:
        return
    raise RuntimeError("This CODESYS version did not remove '%s' from task '%s'." % (name, object_name(task)))


def handler(request):
    project_path = require(request, "projectPath")
    task_name = require(request, "task")

    project = Application().OpenProject(project_path)
    configuration, configuration_path = project.FindTaskConfiguration(request.get("application"))
    matches = [t for t in _tasks(configuration) if _same_name(object_name(t), task_name)]
    task = matches[0] if matches else None

    if request.get("delete"):
        if task is None:
            raise LookupError("Task '%s' was not found in %s." % (task_name, configuration_path))
        log("Deleting task '%s'" % task_name)
        task.remove()
        project.Save()
        return {"deleted": True, "task": task_name, "taskConfiguration": configuration_path, "saved": True}

    created = False
    if task is None:
        if not request.get("create"):
            raise LookupError("Task '%s' was not found in %s. Tasks: %s. Pass create to add it." % (
                task_name, configuration_path, u", ".join(object_name(t) for t in _tasks(configuration))))
        log("Creating task '%s'" % task_name)
        task = configuration.create_task(task_name)
        created = True

    kind = request.get("kind")
    if kind:
        name = KINDS.get(kind.strip().lower().replace(u"_", u""))
        if name is None:
            raise ValueError("Unknown task kind '%s'. Use cyclic, freewheeling, event, external or status." % kind)
        task.kind_of_task = getattr(resolve("KindOfTask"), name)
    for key, attribute in (("priority", "priority"), ("interval", "interval"), ("intervalUnit", "interval_unit"),
                           ("event", "event"), ("externalEvent", "external_event")):
        value = request.get(key)
        if value is not None and value != u"":
            setattr(task, attribute, str(value))

    watchdog = request.get("watchdog") or {}
    for key, attribute in (("enabled", "enabled"), ("time", "time"), ("timeUnit", "time_unit"),
                           ("sensitivity", "sensitivity")):
        if watchdog.get(key) is not None:
            setattr(task.watchdog, attribute, watchdog[key] if key == "enabled" else str(watchdog[key]))

    pous = request.get("pous")
    if pous is not None:
        for name in list(_pou_names(task)):
            _remove_pou(task, name)
        for name in pous:
            task.pous.add(name)
    for name in request.get("removePous") or []:
        _remove_pou(task, name)
    for name in request.get("addPous") or []:
        if _index_of(task, name) >= 0 and not request.get("allowDuplicates"):
            raise ValueError("Task '%s' already calls '%s'." % (task_name, name))
        task.pous.add(name)

    project.Save()
    info = _task_info(task, configuration_path + u"/" + object_name(task))
    info["created"] = created
    info["saved"] = True
    return info


mcp_io.run(handler)
