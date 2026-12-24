# -*- coding: utf-8 -*-
"""
Online access to a PLC through the CODESYS Scripting Engine (`online` global):
communication settings, login / download / online change, start / stop / reset, and
reading, writing and forcing variables.

Every command opens its own online connection and closes it again (logout + dispose)
before the request ends, so the persistent session never stays logged in between calls
and offline edits keep working as usual.

Credentials for a PLC with user management come from the settings page: the server writes
them to a short-lived file named in the request (`deviceCredentialsFile`), like the project
password. Interactive credential prompts are switched off, and dialogs that still appear
(for example "Add Device User" on a PLC without users) are declined by DialogGuard, so a
command fails with an explanation instead of hanging the session.

Compatible with IronPython 2.7 (CODESYS) and CPython 3 (selftest; nothing here runs there).
"""

from __future__ import print_function

import codecs
import json
import os
import time

import mcp_io
from mcp_io import log
from codesys_api import resolve, object_name, _children, _flag, _same_name
from dialog_guard import DialogGuard

DEFAULT_PORT = 11740

# Error codes for the PLC login (device user management). The server keeps the last one per
# project and the settings page shows what the user has to enter.
USER_MISSING = "device_user_missing"      # the PLC has no user yet: a new one must be created
LOGIN_REQUIRED = "device_login_required"  # the PLC has users: enter an existing login
LOGIN_INVALID = "device_login_invalid"    # the stored login was rejected
PASSWORD_POLICY = "device_password_policy"  # creating the first user failed: the PLC's password policy

_LOGIN_HINTS = {
    USER_MISSING:
        u"The PLC has no user yet, so a NEW user must be created. Ask the user to enter the "
        u"user name and password for the new PLC administrator on the settings page (PLC "
        u"login), then, with their agreement, call plc_online with action login and "
        u"createInitialUser true.",
    LOGIN_REQUIRED:
        u"The PLC already has users and asks for a login. Ask the user to enter an EXISTING "
        u"PLC user name and password on the settings page (PLC login).",
    PASSWORD_POLICY:
        u"The PLC refused to create the new user because the password does not meet the PLC's "
        u"password policy (the PLC sets the rules, e.g. minimum length and kinds of characters). "
        u"No user was created. Ask the user to enter a STRONGER password for the new PLC user on "
        u"the settings page (PLC login), then call plc_online with action login and "
        u"createInitialUser true again.",
    LOGIN_INVALID:
        u"The PLC rejected the stored login. Ask the user to correct the PLC user name and "
        u"password on the settings page (PLC login).",
}

# Other dialogs CODESYS may show, mapped to what the caller should do about them.
_DIALOG_HINTS = (
    (u"certificate",
     u"The PLC uses encrypted communication and its certificate is not trusted yet. Log in "
     u"once from the CODESYS IDE and trust the certificate."),
)


class OnlineError(Exception):
    def __init__(self, message, code=None):
        Exception.__init__(self, message)
        self.code = code


def classify_login_failure(dialogs, error_text, has_credentials):
    """Which login problem a failed connect or login shows, from the dialogs CODESYS opened
    (and the server declined) and the error text; None when it is not a login problem."""
    texts = [d.lower() for d in dialogs]
    lowered = (error_text or u"").lower()
    # Only the error text: the Add Device User dialog itself has a "Password policy" label.
    if any(phrase in lowered for phrase in (u"password policy requirement", u"err_password_policy",
                                            u"does not fulfill the password policy")):
        return PASSWORD_POLICY
    if any(u"add device user" in t or u"initial user" in t for t in texts):
        return USER_MISSING
    asked = any(u"login" in t or u"password" in t or u"user name" in t or u"username" in t
                for t in texts)
    refused = any(word in lowered for word in (
        u"authentication", u"authenticat", u"password", u"credentials", u"access denied",
        u"user name", u"username", u"not authorized", u"unauthorized"))
    if asked or refused:
        return LOGIN_INVALID if has_credentials else LOGIN_REQUIRED
    return None


# ---------------------------------------------------------------------------
# Request helpers
# ---------------------------------------------------------------------------

def request_credentials():
    """(username, password) entered on the settings page for this project, or (None, None)."""
    request = mcp_io.CURRENT_REQUEST
    path = request.get("deviceCredentialsFile") if isinstance(request, dict) else None
    if not path or not os.path.isfile(path):
        return None, None
    handle = codecs.open(path, "r", "utf-8-sig")
    try:
        data = json.loads(handle.read() or u"{}")
    finally:
        handle.close()
    return data.get("username") or None, data.get("password") or None


def _online():
    return resolve("online")


def enum_name(value):
    if value is None:
        return None
    text = str(value)
    return text.split(u".")[-1]


_OPERATING_FLAGS = (
    (1, u"program_loaded"), (2, u"download"), (4, u"online_change"),
    (8, u"store_bootproject"), (16, u"force_active"), (32, u"exception"),
    (64, u"run_after_download"), (128, u"store_bootproject_only"), (256, u"exit"),
    (512, u"delete"), (1024, u"reset"), (2048, u"retain_mismatch"),
    (4096, u"bootproject_valid"), (8192, u"load_bootproject"), (16384, u"flow_active"),
    (32768, u"run_in_flash"), (131072, u"core_dump_loaded"),
    (262144, u"executionpoints_active"), (524288, u"core_dump_creating"),
)


def operation_flags(value):
    """OperatingState is a flags enum. The engine prints a combination either as
    "program_loaded, bootproject_valid" or, when it has no name for it, as a
    number ("4097"); both become a list of flag names."""
    if value is None:
        return []
    text = str(value).strip()
    number = None
    try:
        number = int(text)
    except ValueError:
        try:
            number = int(value)
        except Exception:
            number = None
    if number is not None:
        names = [name for bit, name in _OPERATING_FLAGS if number & bit]
        rest = number & ~sum(bit for bit, _ in _OPERATING_FLAGS)
        if rest:
            names.append(u"0x%X" % rest)
        return names
    return [part.strip().split(u".")[-1] for part in text.split(u",") if part.strip()]


# ---------------------------------------------------------------------------
# Project lookup
# ---------------------------------------------------------------------------

def _walk_objects(parent):
    for child in _children(parent):
        yield child
        for nested in _walk_objects(child):
            yield nested


def find_application(project, name=None):
    """The ScriptObject of the named application, or the active (or only) one."""
    applications = [o for o in _walk_objects(project.Object) if _flag(o, "is_application")]
    if not applications:
        raise LookupError("The project has no application.")
    if name:
        for application in applications:
            if _same_name(object_name(application), name):
                return application
        raise LookupError("Application '%s' was not found. Applications: %s" % (
            name, u", ".join(object_name(a) for a in applications)))
    active = None
    try:
        active = project.Object.active_application
    except Exception:
        pass
    if active is not None:
        return active
    if len(applications) == 1:
        return applications[0]
    raise ValueError("The project has several applications (%s) and none is active. Pass application." %
                     u", ".join(object_name(a) for a in applications))


def device_of(application):
    """The PLC device an application belongs to."""
    current = application
    for _ in range(32):
        try:
            current = current.parent
        except Exception:
            current = None
        if current is None:
            break
        if _flag(current, "is_device"):
            return current
    raise LookupError("No PLC device found above application '%s'." % object_name(application))


def find_device(project, name=None, application=None):
    if name:
        devices = [o for o in _walk_objects(project.Object) if _flag(o, "is_device")]
        for device in devices:
            if _same_name(object_name(device), name):
                return device
        raise LookupError("Device '%s' was not found." % name)
    return device_of(find_application(project, application))


# ---------------------------------------------------------------------------
# Communication settings
# ---------------------------------------------------------------------------

def gateways():
    result = []
    for gateway in _online().gateways:
        params = {}
        try:
            for key, value in dict(gateway.config_params).items():
                params[str(key)] = str(value)
        except Exception:
            pass
        result.append({"name": gateway.name, "guid": str(gateway.guid),
                       "host": params.get("0"), "port": params.get("1"), "parameters": params})
    return result


def find_gateway(name_or_guid=None):
    available = list(_online().gateways)
    if not available:
        raise LookupError("No gateway is configured in CODESYS.")
    if not name_or_guid:
        return available[0]
    for gateway in available:
        if _same_name(gateway.name, name_or_guid) or str(gateway.guid).lower() == str(name_or_guid).lower().strip("{}"):
            return gateway
    raise LookupError("Gateway '%s' was not found. Gateways: %s" % (
        name_or_guid, u", ".join(g.name for g in available)))


def communication_settings(device):
    gateway_guid = None
    try:
        gateway_guid = str(device.get_gateway())
    except Exception:
        pass
    gateway_name = None
    for gateway in gateways():
        if gateway["guid"].lower() == (gateway_guid or u"").lower():
            gateway_name = gateway["name"]
    settings = {}
    mode = None
    try:
        comm = device.get_device_communication_settings()
        for name in ("device_name", "device_address", "scanned_device_name", "scanned_ip_address_and_port",
                     "scanned_target_name", "scanned_target_type", "scanned_target_vendor",
                     "scanned_target_version", "secure_online_mode", "monitoring_interval_msec",
                     "prompt_at_login"):
            try:
                value = getattr(comm, name)
                settings[name] = None if value is None else (value if isinstance(value, (bool, int)) else str(value))
            except Exception:
                pass
        mode = enum_name(getattr(comm, "TrackingMode", None))
    except Exception:
        pass
    address = None
    try:
        address = str(device.get_address()) or None
    except Exception:
        pass
    result = {
        "device": object_name(device),
        "gateway": gateway_name,
        "gatewayGuid": gateway_guid,
        "details": settings,
    }
    result.update(connection_target(mode, address, settings))
    return result


def connection_target(mode, address, settings):
    """
    What CODESYS connects by: connectBy (ipAddress, address or deviceName) and its value.

    A device keeps the values of earlier settings: setting an IP address leaves the old
    address in place, and setting an address leaves the old IP address. Only the engine's
    tracking mode tells which one is used, so the unused ones are reported as None (they stay
    visible in details). An engine without the mode gets the address, as it is stored.
    """
    target = {"connectBy": None, "address": address, "ipAddress": _ip_of(address), "deviceName": None}
    if not mode:
        return target
    lowered = mode.lower()
    ip_address = settings.get("scanned_ip_address_and_port")
    if lowered.startswith("ipaddress") and ip_address:
        if u":" not in ip_address:  # the default port is not stored
            ip_address = u"%s:%d" % (ip_address, DEFAULT_PORT)
        return {"connectBy": "ipAddress", "address": None, "ipAddress": ip_address, "deviceName": None}
    if lowered == "name" and settings.get("device_name"):
        return {"connectBy": "deviceName", "address": None, "ipAddress": None,
                "deviceName": settings["device_name"]}
    if address:
        target["connectBy"] = "address"
    return target


def _ip_of(address):
    """CODESYS TCP addresses end in port.ip: "0C47.1000.2DDC.7F00.0001" -> 127.0.0.1:11740."""
    if not address:
        return None
    parts = address.split(u".")
    if len(parts) < 3:
        return None
    try:
        port = int(parts[-3], 16)
        hi, lo = int(parts[-2], 16), int(parts[-1], 16)
    except ValueError:
        return None
    return u"%d.%d.%d.%d:%d" % (hi >> 8, hi & 0xFF, lo >> 8, lo & 0xFF, port)


def set_communication(device, gateway=None, ip_address=None, port=None, address=None, device_name=None):
    gw = find_gateway(gateway or _current_gateway_guid(device))
    if ip_address:
        device.set_gateway_and_ip_address(gw, ip_address, int(port or DEFAULT_PORT))
    elif address:
        device.set_gateway_and_address(gw, address)
    elif device_name:
        device.set_gateway_and_device_name(gw, device_name)
    else:
        raise ValueError("Pass ipAddress, address or deviceName.")


def _current_gateway_guid(device):
    try:
        guid = str(device.get_gateway())
        return guid if guid and guid != u"00000000-0000-0000-0000-000000000000" else None
    except Exception:
        return None


def scan_network(gateway=None):
    gw = find_gateway(gateway)
    log("Scanning the network of gateway '%s'" % gw.name)
    with DialogGuard(decline=True) as guard:
        targets = gw.perform_network_scan()
    result = []
    for target in targets or []:
        def get(name):
            try:
                value = getattr(target, name)
                return None if value is None else str(value)
            except Exception:
                return None
        result.append({
            "deviceName": get("device_name"), "type": get("type_name"), "vendor": get("vendor_name"),
            "deviceId": get("device_id"), "address": get("address"), "parentAddress": get("parent_address"),
            "blockDriver": get("block_driver"), "blockDriverAddress": get("block_driver_address"),
        })
    return {"gateway": gw.name, "targets": result, "dialogs": guard.messages or None}


# ---------------------------------------------------------------------------
# Online application
# ---------------------------------------------------------------------------

class OnlineSession(object):
    """
    with OnlineSession(project, application) as session:
        session.login("keep")
        session.read(["PLC_PRG.x"])

    Applies the credentials of the request, declines any dialog, and always logs out and
    disposes the online application on exit.
    """

    def __init__(self, project, application=None, create_initial_user=False, timeout_seconds=None):
        self.application = find_application(project, application)
        self.device = device_of(self.application)
        self.create_initial_user = create_initial_user
        self.timeout_seconds = timeout_seconds
        self.online_app = None
        self.guard = None
        self.username = None

    def __enter__(self):
        online = _online()
        username, password = request_credentials()
        self.username = username
        try:
            online.clear_all_credentials()
        except Exception:
            pass
        if username:
            online.set_default_credentials(username, password or u"")
        _disable_interactive_credentials(online)

        self.guard = DialogGuard(decline=True)
        self.guard.__enter__()
        try:
            self.online_app = online.create_online_application(self.application)
            if self.timeout_seconds:
                try:
                    self.online_app.timeout = int(self.timeout_seconds) * 1000
                except Exception:
                    pass
            if self.create_initial_user:
                if not username or not password:
                    raise OnlineError(
                        "createInitialUser needs the user name and password for the new PLC user. "
                        + _LOGIN_HINTS[USER_MISSING], USER_MISSING)
                device = self.online_app.get_online_device()
                log("Setting the credentials for the PLC's first user '%s'" % username)
                device.set_credentials_for_initial_user(username, password, True, False)
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, kind, value, traceback):
        if getattr(self, "online_device", None) is not None:
            try:
                if self.online_device.connected:
                    self.online_device.disconnect()
            except Exception as ex:
                log("Disconnect failed: " + mcp_io._describe(ex))
            self.online_device = None
        if self.online_app is not None:
            try:
                if self.online_app.is_logged_in:
                    self.online_app.logout()
            except Exception as ex:
                log("Logout failed: " + mcp_io._describe(ex))
            try:
                self.online_app.Dispose()
            except Exception:
                pass
            self.online_app = None
        if self.guard is not None:
            self.guard.__exit__(None, None, None)
        try:
            _online().clear_all_credentials()
        except Exception:
            pass
        return False

    # -- state -------------------------------------------------------------
    def state(self):
        app = self.online_app
        result = {"application": object_name(self.application), "loggedIn": False}
        try:
            result["loggedIn"] = bool(app.is_logged_in)
        except Exception:
            pass
        if result["loggedIn"]:
            try:
                result["applicationState"] = enum_name(app.application_state)
            except Exception as ex:
                result["applicationState"] = None
                result["applicationStateError"] = mcp_io._describe(ex)
            try:
                result["operatingState"] = operation_flags(app.operation_state)
            except Exception:
                result["operatingState"] = None
            try:
                result["forcedExpressions"] = [str(e) for e in app.get_forced_expressions()]
            except Exception:
                pass
            try:
                user = app.get_online_device().current_logged_on_username()
                result["plcUser"] = str(user) if user else None
            except Exception:
                pass
        return result

    def dialogs(self):
        return list(self.guard.messages) if self.guard is not None else []

    # -- commands ----------------------------------------------------------
    def login(self, mode, delete_foreign_apps=False):
        option = _change_option(mode)
        log("Logging in (%s)" % mode)
        try:
            self.online_app.login(option, bool(delete_foreign_apps))
        except Exception as ex:
            raise self._explain(ex, "Login")
        if not self.online_app.is_logged_in:
            raise self._explain(None, "Login")

    def connect_device(self):
        """Connects to the PLC device without logging in to the application (enough for its
        log); the device login uses the same credentials."""
        device = self.online_app.get_online_device()
        try:
            if not device.connected:
                log("Connecting to the PLC device")
                device.connect()
        except Exception as ex:
            raise self._explain(ex, "Connecting to the PLC")
        self.online_device = device
        return device

    def _wait_for_state(self, wanted, seconds=5.0):
        """The PLC reports a state change a moment after the call returns."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                if enum_name(self.online_app.application_state) == wanted:
                    return
            except Exception:
                return
            time.sleep(0.2)

    def start(self):
        try:
            if enum_name(self.online_app.application_state) == u"run":
                log("The application is already running")
                return False
        except Exception:
            pass
        log("Starting the application")
        self.online_app.start()
        self._wait_for_state(u"run")
        return True

    def stop(self):
        log("Stopping the application")
        self.online_app.stop()
        self._wait_for_state(u"stop")

    def reset(self, kind):
        option = _reset_option(kind)
        log("Reset %s" % kind)
        self.online_app.reset(option)
        # After a reset this connection keeps reporting the old state ("run"); a new
        # login reads the real one.
        try:
            self.online_app.logout()
        except Exception:
            pass
        self.login(u"keep")
        self._wait_for_state(u"stop")

    def create_boot_application(self):
        log("Creating the boot application on the PLC")
        self.online_app.create_boot_application()

    def _expr(self, expression):
        """The online API wants "PLC_PRG.x" or "GVL.x"; a leading application name
        ("Application.PLC_PRG.x", as the IDE watch list shows it) is dropped."""
        return strip_application(expression, object_name(self.application))

    def _read_one(self, expression):
        # Right after a login with forced values on the PLC, the engine answers
        # "Not logged in" for a moment; retry for a few seconds.
        deadline = time.time() + 5.0
        while True:
            try:
                return self.online_app.read_value(expression)
            except Exception as ex:
                if "not logged in" not in mcp_io._describe(ex).lower() or time.time() > deadline:
                    raise
                time.sleep(0.25)

    def read(self, expressions):
        values = []
        for expression in expressions:
            try:
                value = self._read_one(self._expr(expression))
                values.append({"expression": expression, "value": _text(value)})
            except Exception as ex:
                values.append({"expression": expression, "value": None, "error": mcp_io._describe(ex)})
        return values

    def prepare(self, values):
        for expression, value in values:
            try:
                self.online_app.set_prepared_value(self._expr(expression), value)
            except Exception as ex:
                raise OnlineError("Cannot set '%s': %s" % (expression, mcp_io._describe(ex)))

    def write_prepared(self):
        try:
            self.online_app.write_prepared_values()
        except Exception as ex:
            raise OnlineError("Writing failed: %s%s" % (mcp_io._describe(ex), _failed(ex)))

    def force_prepared(self):
        try:
            self.online_app.force_prepared_values()
        except Exception as ex:
            raise OnlineError("Forcing failed: %s%s" % (mcp_io._describe(ex), _failed(ex)))

    def unforce(self, expressions, restore=False):
        if not expressions:
            log("Unforcing all values")
            self.online_app.unforce_all_values()
            return
        for expression in expressions:
            self.online_app.set_unforce_value(self._expr(expression), bool(restore))
        self.force_prepared()

    def _explain(self, ex, what):
        dialogs = self.dialogs()
        hints = []
        for message in dialogs:
            lowered = message.lower()
            for needle, hint in _DIALOG_HINTS:
                if needle in lowered and hint not in hints:
                    hints.append(hint)
        error_text = mcp_io._describe(ex) if ex is not None else u""
        code = classify_login_failure(dialogs, error_text, bool(self.username))
        if code is not None:
            hints.insert(0, _LOGIN_HINTS[code])
        text = what + " failed"
        if error_text:
            text += ": " + error_text
        if dialogs:
            text += ". CODESYS showed (and the server declined): " + u" | ".join(d[:200] for d in dialogs)
        if hints:
            text += ". " + u" ".join(hints)
        return OnlineError(text, code)


def strip_application(expression, application_name):
    text = (expression or u"").strip()
    if application_name:
        prefix = application_name + u"."
        if text.lower().startswith(prefix.lower()) and len(text) > len(prefix):
            return text[len(prefix):]
    return text


def _failed(ex):
    try:
        failed = list(ex.failed_expressions)
        return " (failed: " + u", ".join(str(f) for f in failed) + ")" if failed else ""
    except Exception:
        return ""


def _text(value):
    return None if value is None else mcp_io._to_text(value)


def _disable_interactive_credentials(online):
    """No credential dialogs: a missing or wrong password must fail, not wait for a click."""
    try:
        kinds = resolve("CredentialSourceKind", required=False)
        value = getattr(kinds, "None") if kinds is not None else 0
        online.auth_fallback_modes = value
    except Exception:
        try:
            online.auth_fallback_modes = 0
        except Exception as ex:
            log("Could not turn off credential prompts: " + mcp_io._describe(ex))


_CHANGE_OPTIONS = {
    "keep": "Keep",            # log in, change nothing on the PLC
    "download": "Never",       # full download (no online change)
    "online_change": "Try",    # online change, full download when not possible
    "online_change_only": "Force",
}


def _change_option(mode):
    name = _CHANGE_OPTIONS.get((mode or u"keep").lower())
    if name is None:
        raise ValueError("Unknown login mode '%s'." % mode)
    enum = resolve("OnlineChangeOption")
    return getattr(enum, name)


def _reset_option(kind):
    names = {"warm": "Warm", "cold": "Cold", "origin": "Original"}
    name = names.get((kind or u"warm").lower())
    if name is None:
        raise ValueError("Unknown reset kind '%s': use warm, cold or origin." % kind)
    return getattr(resolve("ResetOption"), name)
