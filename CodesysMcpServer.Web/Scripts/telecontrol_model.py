# -*- coding: utf-8 -*-
"""Find a controller's Telecontrol configurator and the plug-in model that holds its configuration.

The WAGO Telecontrol Configurator (WAGO PFC controllers) and the CODESYS Telecontrol
Configurator (IEC 60870-5-104 server for CODESYS runtimes) are separate products with their
own plug-in, project format, libraries and runtime. Callers branch on the returned flavor.
"""
from __future__ import print_function


CONFIGURATORS = {
    (33002, u"108F 0003"): "wago",
    (33001, u"108F 0002"): "codesys",
}
LABELS = {"wago": "WAGO Telecontrol", "codesys": "CODESYS Telecontrol"}
TELECONTROL_SERVER_ASSEMBLY = "TelecontrolStore.Core.IEC60870.Server"


def configurator(project, controller_path):
    controller = project.ResolveParent(controller_path)
    devices = []
    for child in controller.get_children(False):
        if not getattr(child, "is_device", False):
            continue
        ident = child.get_device_identification()
        flavor = CONFIGURATORS.get((ident.type, ident.id))
        if flavor:
            devices.append((child, flavor))
    if len(devices) != 1:
        raise ValueError("Expected one WAGO or CODESYS Telecontrol Configurator under " + controller_path)
    return controller, devices[0][0], devices[0][1]


def configuration(project, controller_path):
    import System

    controller, _, flavor = configurator(project, controller_path)
    assemblies = dict((a.GetName().Name, a) for a in System.AppDomain.CurrentDomain.GetAssemblies())
    if flavor == "wago":
        assembly = assemblies.get("Wago.Telecontrol.Core")
        if assembly is not None:
            manager = assembly.GetType("Wago.Telecontrol.Core.Data.CDataManager")
            projects = manager.GetProperty("ProjectList").GetValue(None, None)
            for model in projects.Projects:
                if model.DeviceID == controller.guid:
                    return model, flavor
        raise RuntimeError("The WAGO Telecontrol plug-in has not loaded this controller's configuration.")
    assembly = assemblies.get("TelecontrolStore.Core.IEC60870.Server")
    if assembly is not None:
        manager = assembly.GetType("Telecontrol.Core.IEC60870.Server.Data.CDataManager")
        projects = manager.GetProperty("ProjectList").GetValue(None, None)
        for model in projects.GetProjects():
            if model.DeviceID == controller.guid:
                return model, flavor
    raise RuntimeError("The CODESYS Telecontrol plug-in has not loaded this controller's configuration. "
                       "Check that the Telecontrol package is installed in the selected profile.")


def assemblies():
    import System
    return dict((a.GetName().Name, a) for a in System.AppDomain.CurrentDomain.GetAssemblies())
