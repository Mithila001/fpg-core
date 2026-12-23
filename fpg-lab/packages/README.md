# Experimental Core packages

The active experiments use the official checkout of fpg-core. Add a snapshot
when an experiment requires a Core change. Record its originating Core version
or Git revision, the changes it contains and how to install it. Identify the
selected variant in each consuming experiment's README.

Install variants that share the Python package name fpg_core in separate
environments and invoke them in separate processes. Python caches imports by
module name. Directory layout alone cannot isolate variants. Keep snapshots out
of Lab's normal package discovery and keep [Core](../../src/fpg_core) independent.
