# Joint engine + n8n rollback (V4.0.3 -> V4.0.2)

1. Stop only V4 MCP (:8773) and bridge (:8772) processes — leave legacy 8768-8771.
2. Robocopy backup app -> live app: C:\Users\paulm\PMC-backups\pre-v403-20261216-100548\app
3. Restore n8n: stop pmc-n8n container; restore volume files from backup\n8n\home-node-n8n (or re-import PMCAutonomous015-export); start pmc-n8n.
4. Hidden start Start-PmcAi.ps1 -EmbeddedWorker then Start-Mission015Bridge.ps1.
5. Prove healthz 4.0.2 on :8773/:8772; n8n health ok; mission count 11.
