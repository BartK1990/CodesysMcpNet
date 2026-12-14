---
title: Editing code objects
description: Create an interface, implement it in a function block, and delete code objects.
---

To create an empty interface in an existing folder, call `pou_create` with
`{"request":{"name":"I_Status","type":"ITF","parentPath":"POUs"}}`.
An interface has a declaration and no implementation.

For a function block that implements it, include `FUNCTION_BLOCK FB_Status IMPLEMENTS I_Status`
in the full declaration passed to `pou_create`. For an existing FB, read `pou_content`,
edit its header, and pass the full edited declaration to `pou_update` as `newDeclaration`.
Omit `newCode` to preserve the implementation.

To delete the interface, first remove any references you no longer need. Then call
`object_delete` with `{"request":{"path":"POUs/I_Status"}}`. Use the exact path shown
by `structure`, including folders and case. For a member, append its dotted member
chain, for example `POUs/FB_Status.Reset`. Deletion also removes children and saves
the configured project or source library. It does not rewrite references. Use `compile`
to check the remaining code.

The REST counterparts take the inner `request` object directly as the POST body.

## Smaller edits

- `variables_update` adds, changes or removes single variables of a GVL or POU declaration
  without resending it (comments, pragmas and formatting stay). `gvl_create` adds
  `{attribute 'qualified_only'}` by default; pass `qualifiedOnly: false` for plain names.
- `task_update` creates, changes or deletes tasks and their POU calls. CODESYS cannot disable a
  task: remove its calls instead (`pous: []`).
- `build_properties` sets compiler defines (e.g. `DNP3_LogErrors` on the application), exclude
  from build and similar properties; `project_copy` saves a copy of the `.project` next to it.
