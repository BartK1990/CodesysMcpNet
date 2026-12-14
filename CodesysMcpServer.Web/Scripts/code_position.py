# -*- coding: utf-8 -*-
"""
POST /code-position

Maps a code address, as the PLC reports it for an exception (area and offset, or a log line
that contains them), to the POU, source line and statement. Uses the compile information of
the code on the PLC when CODESYS has it, otherwise newly generated code (which only matches
while the project is unchanged since the download). No PLC connection needed.
"""

from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from mcp_io import log, require
from codesys_api import Application

import codesys_internals
import online_api


def handler(request):
    project_path = require(request, "projectPath")
    area = request.get("area")
    offset = request.get("offset")
    text = request.get("text")
    if (area is None or offset is None) and text:
        parsed = codesys_internals.parse_code_position(text)
        if parsed is None:
            raise ValueError("The text names no area and offset (e.g. 'Area: 3, Offset: 0x4D60C').")
        area, offset = parsed
    if area is None or offset is None:
        raise ValueError("Pass area and offset (decimal, 0x.. or 16#..), or text containing them.")
    area = codesys_internals.parse_number(area)
    offset = codesys_internals.parse_number(offset)

    project = Application().OpenProject(project_path)
    application = online_api.find_application(project, request.get("application"))
    result = codesys_internals.code_position(project.Object, application, area, offset)
    log("Area %d offset 0x%X -> %s line %s" % (area, offset, result.get("pou"), result.get("line")))
    return result


mcp_io.run(handler)
