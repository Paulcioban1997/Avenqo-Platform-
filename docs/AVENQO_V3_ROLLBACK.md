# AVENQO V3 rollback

This work is local on `cursor/avenqo-cosmic-premium-v3-9d53`. Nothing was pushed or deployed.

To discard unpushed work after review, reset the local branch to `e5fdb209` (Compliance 001 docs tip) or to the last wanted commit.

No destructive migration was added. Employee locale uses existing `users.ui_preferences`. Rollback of locale data is a JSON key removal, not a schema drop.

The legacy CRM markers endpoint remains, so the previous globe client can be restored independently of the new snapshot API.
