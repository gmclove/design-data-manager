# Project Preferences

## Revit Macro Testing

- For small Revit implementation tests, prefer building a focused macro in the user's `GLoveMacros` module and running it in the live scratch project.
- Test actual behavior with a purpose-built macro rather than relying on copied inspection-macro output or messages as a substitute.
- Keep test macros scoped to clearly named disposable elements.
- When testing is complete, ask whether the user wants temporary macros and related test commands cleaned up before removing them.
