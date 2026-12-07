# LERM Mobile

One mobile app used by several construction-materials testing labs, each running its own Odoo server with its own process.

## Labs

**Lab**:
A testing-lab customer running its own LERM Odoo server, with its own variations of the SRF, sample and ELN process.
_Avoid_: client, branch, site

**Live lab**:
A lab currently using LERM in production and expected to work with the mobile app: knack17, structwel, nbml, geonyms, genstru, Makeinfra.
_Avoid_: active branch

**Dead lab**:
A lab code line no longer supported by the mobile app (emtv, experimental, infra_demo, lerm_17, nerlt, smtesting, ssl).

## Mobile

**Mobile contract**:
The full set of requests the mobile app may make to a lab's server and the answers it expects back. Every live lab must honour the same mobile contract.
_Avoid_: API, endpoints, backend

**Contract version**:
A single number naming which edition of the mobile contract a lab's server speaks. The app compares it to the editions it understands and asks the user to update the app, or the lab to update its server, when they don't match.
_Avoid_: app version, module version

**Feature**:
A part of the mobile app that a lab may or may not support (e.g. adding samples, FTP, PDF reports). Each lab's server says which features it supports; the app shows only those.
_Avoid_: capability, flag, module
