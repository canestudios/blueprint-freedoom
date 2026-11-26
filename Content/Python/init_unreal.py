# Runs when the editor's Python starts: offers this project's MCP tool (doom_tools.py) when the MCP plugins are on.
try:
    from toolset_registry.registration import Registration
except ImportError:
    Registration = None

if Registration is not None:
    import doom_tools

    doom_tools.registration = Registration([doom_tools.PythonTools])
    doom_tools.registration.register()
