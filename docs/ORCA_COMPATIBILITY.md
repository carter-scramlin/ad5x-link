# Orca compatibility discovery

Verified source: OrcaSlicer wiki commit [`69e710b7d15773d427c471b258d72d96131d5cf9`](https://github.com/OrcaSlicer/OrcaSlicer/wiki), cloned read-only into the development scratch directory. Raw root `plugin_development.md` and `plugin_system.md` URLs returned 404 because these files now reside under `developer_reference/plugin_development/` in the wiki source checkout. The GitHub wiki page IDs still use the original page names.

The current source documents real embedded Python capabilities: `orca.base`, `@orca.plugin`, `register_capabilities`, `orca.script.ScriptPluginCapabilityBase`, `orca.printer_agent.PrinterAgentBase`, pages, host read access and permission requests. Single-file packages use PEP 723 metadata and live under the Orca data directory `orca_plugins/<plugin>/`. The docs explicitly warn that their examples are illustrative, not shipped verified examples. `requires-python` metadata is currently not enforced by that loader. Permission auditing is a boundary, not a complete sandbox.

**No installed desktop Orca build has been accessed or tested. A minimum compatible release is therefore not established.** We do not ship an untested integration and call it installable or compatible. M4 remains pending.

| Integration | Status |
|---|---|
| Explicit-export Python companion → application library | Implemented and HTTP-transport tested; real local app integration test is recorded in the implementation status |
| Orca plugin installation/load/export hooks on an installed release | Pending installed-build access |
| Automatic export of current plate | Not implemented |
| Profile/material synchronization | Not implemented |
| Shared print/mapping confirmation | Not implemented |
| Direct Orca-to-ZMod | Existing optional bypass; not an app-tracked transaction |

The companion uses no G-code postprocessing hook and never requests physical print start. No plugin permission is requested on the user's desktop, because nothing has been installed there.
