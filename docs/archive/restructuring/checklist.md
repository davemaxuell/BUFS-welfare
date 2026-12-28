# Checklist of the restructuring

The ten phases of the work, with what each one ended in. The numbers are from the days of the work, 28 and 29 December 2026.

| Phase | What was done | How it was proven |
| --- | --- | --- |
| 1. Audit | Eight readers described every file of the project. A table gave each old file its new place. | [Old and new places](old-and-new-places.md) |
| 2. Way back and baseline | A full copy with 1,229 checksums. 3,470 tests, 432 recorded answers of the server and 48 fingerprints of prompts, before any change. | The tests ran on the unchanged files. |
| 3. Own project | `pyproject.toml`, `uv.lock`, `.env.example`, and browser-use fixed at one commit. | The old tests ran in the new environment. |
| 4. Package and features | One package `app/` with a folder for each feature. A script moved the files. | Every module can be imported alone. |
| 5. Shared parts | The private sessions, the private browser, the database, the queue and the AI model are in `app/core/`. | The recorded answers of the server were compared. |
| 6. Page | The scripts and styles are in folders with the names of the features. | The page made the same 5,274 calls while it loaded. Pictures of old and new were compared pixel by pixel. |
| 7. Tests and evaluation | One folder for each kind of test. The features have the same names as in `app/`. | Every old test exists in the new place. |
| 8. Containers and data | The Dockerfiles are in `infrastructure/docker/`, the saved data in `data/`, other projects in `third_party/`. | The images were built, and tests signed in to made-up sites in them. Old and new code read the same content from a copy of the saved data. |
| 9. Documents | Pages for the architecture, for each feature, for common tasks and for decisions. | A test checks each link and each named path. |
| 10. Checks and review | All tests, a comparison with the old state, nine AI reviewers, and the installation into the project folder. | [What was checked](README.md#what-was-checked). The installation compared every file, the keys and the saved data, and would have taken everything back at the first difference. |
