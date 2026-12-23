# Upgrade notes

Each release that needs more than `helm upgrade` or `docker compose pull && up -d` has a page here: settings renamed
or removed, a migration that takes long on a big database, a change of default you may want to keep the old way.
Read every page between the release you run and the one you go to, oldest first. The
[CHANGELOG](https://github.com/marunsct/AgentCanvas/blob/main/CHANGELOG.md) lists everything else.

`scripts/release.py cut` starts a release's page and adds it to this table.

| Release | Date |
|---|---|
