# Termical_Coding_Agent
A terminal Native Coding Agent

## Known limits

- **Repo map (`find_dependents`, `related_tests`)** reads Python files only, using `ast`.
  It sees `import x`, `from x import y`, relative imports, and `importlib.import_module("x")`
  or `__import__("x")` with a fixed name. Imports whose name is computed at runtime are invisible.
  Imports under `if TYPE_CHECKING:` are ignored (they never run). Imports inside functions count as
  dependencies but not as import cycles, since they run later. Files with a syntax error are skipped
  and named in the tool's output.
