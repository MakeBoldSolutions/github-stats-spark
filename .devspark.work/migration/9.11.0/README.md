# DevSpark 9.11.0 Migration

On 2026-12-16 this repository stopped using `.documentation/`. [moves.json](moves.json) lists every old path and its new path. A `null` destination is a file that was removed because it was a duplicate or an empty placeholder.

- Lasting documents moved to `.knowledge/`.
- Active work, audits and pull request reviews moved to `.devspark.work/`.
- Finished work moved to `.archive/2026-12-16/`.
- `legacy-framework/` holds old DevSpark scripts and templates. Nothing runs them. To reuse one, compare it with the current stock file and put only your change in `.devspark.work/scripts/`.
