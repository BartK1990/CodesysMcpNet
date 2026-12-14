# -*- coding: utf-8 -*-
"""Record and dismiss modal message boxes that plug-ins open while a script runs.

Headless CODESYS (--noUI) still shows some plug-in message boxes, which block the script
until someone clicks them. DialogGuard watches the top-level windows of this process on a
background thread through UI Automation, records their text and presses OK (or Close).

    with DialogGuard() as guard:
        do_work()
    guard.messages  # [u"Error: ...", ...]

With decline=True (used around online commands) the guard also handles WinForms dialogs,
not only standard Win32 message boxes, and answers them with Cancel / No / Close rather
than OK: a dialog that asks something while a script runs (for example "Add Device User"
when the PLC has no user yet) must be refused, never accepted on the user's behalf.
"""
from __future__ import print_function

import os

ACCEPT = (u"OK", u"Close", u"Schließen")
DECLINE = (u"Cancel", u"No", u"Close", u"Abbrechen", u"Nein", u"Schließen", u"OK")
BM_CLICK = 0x00F5
WM_CLOSE = 0x0010


def _post(handle, message):
    """PostMessage to a native window; False when ctypes or the handle is unavailable."""
    try:
        import ctypes
        return bool(handle) and bool(ctypes.windll.user32.PostMessageW(int(handle), message, 0, 0))
    except Exception:
        return False


def _press(button, invoke_pattern):
    # A posted BM_CLICK does not wait for the dialog's thread. UI Automation's Invoke on a
    # MessageBox button fails ("Hot key is already registered") while the box is modal.
    if not _post(button.Current.NativeWindowHandle, BM_CLICK):
        button.GetCurrentPattern(invoke_pattern.Pattern).Invoke()


class DialogGuard(object):
    def __init__(self, interval=0.3, decline=False):
        self.messages = []
        self._decline = decline
        self._interval_ms = int(interval * 1000)
        self._stop = None
        self._thread = None
        self._seen = set()

    def __enter__(self):
        try:
            import clr
            clr.AddReference("UIAutomationClient")
            clr.AddReference("UIAutomationTypes")
            from System.Threading import ManualResetEvent, Thread, ThreadStart
        except Exception:
            return self  # Not under CODESYS / .NET: nothing to guard.
        # A .NET thread, not threading.Thread: IronPython's threading module calls
        # sys.exc_clear() when a thread ends, and CODESYS logs the resulting Python 3
        # DeprecationWarning as a script error that later shows up in compile results.
        self._stop = ManualResetEvent(False)
        self._thread = Thread(ThreadStart(self._run))
        self._thread.IsBackground = True
        self._thread.Start()
        return self

    def __exit__(self, kind, value, traceback):
        if self._thread is not None:
            self._stop.Set()
            self._thread.Join(5000)
        return False

    def _run(self):
        try:
            self._watch()
        except Exception:
            pass  # An exception escaping a .NET thread would terminate CODESYS.

    def _watch(self):
        from System.Windows.Automation import (AutomationElement, Condition, ControlType, InvokePattern,
                                               PropertyCondition, TreeScope)
        pid = os.getpid()
        try:
            import System
            pid = System.Diagnostics.Process.GetCurrentProcess().Id
        except Exception:
            pass
        mine = PropertyCondition(AutomationElement.ProcessIdProperty, pid)
        while not self._stop.WaitOne(0):
            try:
                for window in AutomationElement.RootElement.FindAll(TreeScope.Children, mine):
                    if window.Current.ClassName != u"#32770" and not self._decline:  # standard Win32 dialog
                        continue
                    if self._decline and (window.Current.IsOffscreen or not window.Current.IsEnabled):
                        continue
                    texts = [e.Current.Name for e in window.FindAll(
                        TreeScope.Descendants, PropertyCondition(AutomationElement.ControlTypeProperty,
                                                                 ControlType.Text)) if e.Current.Name]
                    key = (window.Current.NativeWindowHandle, tuple(texts))
                    if key not in self._seen:
                        self._seen.add(key)
                        title = window.Current.Name or u""
                        self.messages.append((title + u": " if title else u"") + u" ".join(texts))
                    buttons = window.FindAll(TreeScope.Descendants, PropertyCondition(
                        AutomationElement.ControlTypeProperty, ControlType.Button))
                    names = DECLINE if self._decline else ACCEPT
                    accept = [x for n in names for x in buttons if x.Current.Name == n]
                    if accept:
                        _press(accept[0], InvokePattern)
                    else:
                        _post(window.Current.NativeWindowHandle, WM_CLOSE)
            except Exception:
                pass  # Windows can vanish between enumeration and access.
            self._stop.WaitOne(self._interval_ms)
