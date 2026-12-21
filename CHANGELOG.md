# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Calendar Versioning](https://calver.org/).

## [Unreleased]

## [2026.12.2] - 2026-12-21

### Added

- (users) reminder that github is not actively monitored

### Changed

- (users) GUI: Updated conversion need tags (#140)

## [2026.12.1] - 2026-12-03

### Fixed

- (users) mac binaries were unavailable for two releases, due to using retired macos runner version

## [2026.12.0] - 2026-12-03

### Fixed

- (CLI) Handle the empty segmented object case (#132)

### Added

- (CLI) Validate user input for URLs and token (#136)

## [2026.11.0] - 2026-11-13

### Changed

- Dependency updates and related fixes in GUI and CLI
- replaced `npm install` with `npm ci` in CI job
- use new runners in CI pipelines

### Fixed

- ec2 credential reuse in gui
- Fixed failing lint-format-gui job on renovate branches due to package registry specification (#130)

### Added

- pip install build pipeline to verify version compatibility doesn't accidentally break (by renovate)

## [2026.10.8] - 2026-10-23

### Fixed

- Fixed InvalidPart error caused by upload part number starting at 0 in CLI (#128)
- Fixed errors caused by empty files in migration and migrated file deletion GUI and CLI (#126, #127)

## [2026.10.7] - 2026-10-20

### Fixed

- Fixed bucket size to include segments size when v3 objects are present (#125)
- (users) typo

### Added

- Skip migrating and deleting v1 objects in GUI (#123)

## [2026.10.6] - 2026-10-15

### Fixed

- v1 objects no longer pruned during migration
- Fix migration failing when corresponding segments bucket doesn't exist (#124)

### Changed

- (users) migration CLI tool now alerts user when v1 objects are found in migration, as they cannot currently be migrated.

## [2026.10.5] - 2026-10-14

### Fixed

- (users) ServerDisconnected error on CLI should no longer cause migration to stop
- (users) v1 object segments aren't correctly discovered, causing segments to not be migrated
- v1 object segments aren't correctly discovered, causing segments to not be migrated
- Fix item count and size after migration showing as 0 on v3 objects (#120)
- progress bar handling
- Do not attempt to preserve bucket owner access when bucket doesn't exist (#118)
- Extend s3 client read timeout to alleviate read timeout errors (#119)

### Changed

- (users) CLI migration tool now skips v1 files if they contain non-uniformly sized segments
- CLI migration tool now skips v1 files if they contain non-uniformly sized segments

## [2026.10.4] - 2026-10-09

### Fixed

- legacy build

## [2026.10.3] - 2026-10-09

### Changed

- verification method is now enforced to be hard
- file deletion wording

## [2026.10.2] - 2026-10-08

### Added

- (users) migration CLI now prints out a migration report when migration finishes, similarly to the GUI

### Fixed

- (users) binary failing to migrate bucket with ääkköset

## [2026.10.1] - 2026-10-07

### Fixed

- (users) migration state filename containing illegal characters for windows
- (users) hardware migration fails for objects uploaded to a shared bucket by a non-owner project
- hardware migration fails for objects uploaded to a shared bucket by a non-owner project

### Added

- (users) cli migration tool logging console output to file "migration-logfile-cli.log" automatically

## [2026.10.0] - 2026-10-01

### Fixed

- Fixed GUI s3-accessible buckets failing to use s3 multipart copy
- Fixed CLI migration marking failed objects as migrated

## [2026.9.6] - 2026-09-29

### Changed

- reset objects in conventionalCopyObject

### Removed

- unnecessary logging of bytes objects in gui

### Fixed

- (users) large files causing migration to fail

## [2026.9.5] - 2026-09-28

### Fixed

- Fix after-migration deletion only deleting max 1000 objects

## [2026.9.4] - 2026-09-24

### Fixed

- github pipeline building broken binaries

## [2026.9.3] - 2026-09-24

### Fixed

- Fix migrated bucket status showing as not migrated (#108)

## [2026.9.2] - 2026-09-24

### Changed

- (users) increase log size

## [2026.9.1] - 2026-09-23

### Added

- (users) the migration CLI can now delete the empty buckets resulting from migration.
- (users) the migration CLI prompts for deletion either with full checksums or Allas checksums for verification.
- (users) the migration CLI can now clean up the migrated files.
- the migration CLI can now delete the empty buckets resulting from migration.
- the migration CLI hard mode deletion by calculating fresh checksums from the full object.
- the migration CLI soft mode deletion with checksums on Allas.
- the migration CLI now has `--debug` and `--verbose` flags for altering the level of displayed information.
- the migration CLI can now clean up the migrated files.
- Prevent converted bucket name collisions in CLI (#100)
- Sync shares with sharing API during sharing migration (#105)

### Changed

- (users) request CSC username and password instead of generic Openstack username and password.
- Update SD Connect link to PROD (#107)

## [2026.9.0] - 2026-09-16

### Changed

- Updated new version date
- Updated GUI bucket deletion prompt (#98)
- Undo non-urgent conversion status text change

### Added

- Add new shares to SD Connect sharing DB based on converted bucket policy and sharing whitelist
- missing docstrings

### Fixed

- Fixed migrated bucket bytesDone not incremented ()
- Clear previous migration state when migration not resumed on CLI (#102)
- (users) unclosed client causing unnecessary output in terminal
- bumped pre-commit black version

### Removed

- Removes alert on needed quota for migration (#101)

## [2026.8.6] - 2026-08-18

### Fixed

- import boto requirements as a hidden import when building binaries

## [2026.8.5] - 2026-08-18

### Fixed

- Remove remaining parts of win arm builds, left over as an oversight

## [2026.8.4] - 2026-08-18

### Deprecated

- (users) Windows CLI arm builds removed as not supported by `windows-curses`

## [2026.8.3] - 2026-08-18

### Changed

- import `windows-curses` to allow using the selection screens on windows

## [2026.8.2] - 2026-08-18

### Fixed

- the release workflows were referring to incorrect prior step due to being copied from `sd-lock-util`

## [2026.8.1] - 2026-08-18

### Fixed

- Filter out segments buckets from bucket selection (#90)

### Added

- (users) Github page should now have multi-platform portable binary releases of the SD Connect S3 Migrate CLI
- Github page should now have multi-platform portable binary releases of the SD Connect S3 Migrate CLI
- Added error handling for CLI (#89)

## [2026.8.0] - 2026-08-12

### Changed

- Updated non-urgent conversion status text
- (users) Updated Conversion Complete step with before and after bucket data (#70)
- (users) Updated text on Conversion in Process step (#72)
- (users) Updated text on API key step (#67)
- adjusted the estimated migration speed
- (users) updated time estimation
- (users) Updated login page text (#64)

### Added

- (users) new CLI implementation in Python that more closely matches the functionality of the UI
- rewrite the CLI in Python to support resumable migration and migration report generation
- Added original object and bucket deletion (#5)
- (users) log file containing useful debug information at `~/Documents/SD-Connect-S3-Migrate/migration-logfile.log`
- logging of browser console to file via `electron-log`
- Prevent converted bucket name collision (#78)
- Retry header operations on failure (#76)
- Revert previous manifest if object copy fails (#77)
- (users) migration reports are now available in the migrated bucket after migration finishes.
- Prevent app suspension during migration (#60)
- Check existing bucket policy before sharing migration (#74)
- (users) Added progress bars in Conversion step (#71)
- (users) Added an alert for projects over 1 TB (#66)
- (users) The migration can now be resumed if the tool is closed prematurely, or crashes while migrating
- Add the migration state typing in JSDoc format
- Add the migration state hardcoded save location in the user `Documents` folder
- (users) Added Re-enter API key view (#38)

### Fixed

- Fixed object caching causing migration errors (#48)
- Fixed migration report ending up in the wrong bucket
- Make logging more readable (#84)
- Convert dots to dashes in bucket names (#79)

## [2026.4.19] - 2026-04-24

### Fixed

- wrong path in legacy build github action

### Added

- automatic version bumping on release

## [2026.4.18] - 2026-04-24

### Fixed

- added missing version tag to cli build pipeline
- Fix buckets with non-Latin letters in bucket name not tagged as urgent (#57)
- (users) Add forgotten links to docs (#63)

### Added

- cli legacy appimage build pipeline

## [2026.4.17] - 2026-04-17

### Removed

- (users) ARM windows builds no longer available due to issues with build automation

## [2026.4.16] - 2026-04-17

### Changed

- Github action no longer tries to run platform specific makers, letting forge to automatically pick the correct one

## [2026.4.15] - 2026-04-16

### Fixed

- explicitly define GITHUB_TOKEN in the publish step

## [2026.4.14] - 2026-04-16

### Added

- (users) Added links to instructions in user docs (#43)
- (users) Added end-of-year status to buckets

### Changed

- (users) packaged versions now point to SD Connect QA by default
- GitHub build pipeline now uses `@electron-forge/publish-github` for built-in publish support (watch out for regressions, may revert if necessary)
- dev mode application now points to SD Connect DEV by default

## [2026.4.13] - 2026-04-10

## [2026.4.12] - 2026-04-10

## [2026.4.11] - 2026-04-10

## [2026.4.10] - 2026-04-10

## [2026.4.9] - 2026-04-10

## [2026.4.8] - 2026-04-10

## [2026.4.7] - 2026-04-10

## [2026.4.6] - 2026-04-10

## [2026.4.5] - 2026-04-09

## [2026.4.4] - 2026-04-09

## [2026.4.3] - 2026-04-09

## [2026.4.2] - 2026-04-09

## [2026.4.1] - 2026-04-09

## [2026.4.0] - 2026-04-09

### Added

- automatic builds for distributables using a makefile
- (users) SD Connect v3 migration GUI can now copy over the Vault sharing when the bucket name changes to preserve `Collaborate` and `Transfer` access rights
- (users) SD Connect v3 migration GUI now supports migrating bucket headers when the bucket name changes to preserve file decryption access
- (users) SD Connect v3 migration GUI now supports migrating sharing from Swift ACLs to S3 bucket policies
- (users) CLI script can now be used to migrate bucket sharing as well
- use sd-lock-util sharing migration functionality to migrate sharing
- bash CLI tool now has scripts for building an AppImage of the script
- (users) a simple bash script for migrating urgent (containing whitespace) buckets in a single command
- a simple bash script for migrating urgent (containing whitespace) buckets in a single command
- Configure UI linting and formatting (#37)
- (users) the UI can now be used to copy over Swift objects to S3 compatible bucket naming scheme and file format
- bucket creation
- ec2 credential retrieval
- barebones migration progress tracking view
- barebones migration results view
- sharing ACL conversion from Swift ACL to AWS bucket policies
- object copy and multipart migration capability

### Changed

- Updated Conversion Complete step accordingly to Figma design (#29)
- Polish Data Conversion step accordingly to design (#28)
- Updated conversion need statuses
- Adjust Select buckets step accordingly to Figma design (#27)
- Adjust token step to Figma design (#26)
- Adjust project selection step accordingly to Figma (#25)
- Updated login view accordingly to Figma (#24)

### Fixed

- (users) migration bash script no longer uses incorrect project when first item on ec2 credential list is not owned by active project
- migration bash script no longer uses incorrect project when first item on ec2 credential list is not owned by active project
- Fixed app flow between the steps (#11)


[Unreleased]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.12.2...HEAD
[2026.12.2]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.12.1...2026.12.2
[2026.12.1]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.12.0...2026.12.1
[2026.12.0]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.11.0...2026.12.0
[2026.11.0]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.8...2026.11.0
[2026.10.8]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.7...2026.10.8
[2026.10.7]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.6...2026.10.7
[2026.10.6]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.5...2026.10.6
[2026.10.5]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.4...2026.10.5
[2026.10.4]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.3...2026.10.4
[2026.10.3]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.2...2026.10.3
[2026.10.2]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.1...2026.10.2
[2026.10.1]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.10.0...2026.10.1
[2026.10.0]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.9.6...2026.10.0
[2026.9.6]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.9.5...2026.9.6
[2026.9.5]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.9.4...2026.9.5
[2026.9.4]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.9.3...2026.9.4
[2026.9.3]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.9.2...2026.9.3
[2026.9.2]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.9.1...2026.9.2
[2026.9.1]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.9.0...2026.9.1
[2026.9.0]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.8.6...2026.9.0
[2026.8.6]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.8.5...2026.8.6
[2026.8.5]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.8.4...2026.8.5
[2026.8.4]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.8.3...2026.8.4
[2026.8.3]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.8.2...2026.8.3
[2026.8.2]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.8.1...2026.8.2
[2026.8.1]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.8.0...2026.8.1
[2026.8.0]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.19...2026.8.0
[2026.4.19]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.18...2026.4.19
[2026.4.18]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.17...2026.4.18
[2026.4.17]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.16...2026.4.17
[2026.4.16]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.15...2026.4.16
[2026.4.15]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.14...2026.4.15
[2026.4.14]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.13...2026.4.14
[2026.4.13]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.12...2026.4.13
[2026.4.12]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.11...2026.4.12
[2026.4.11]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.10...2026.4.11
[2026.4.10]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.9...2026.4.10
[2026.4.9]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.8...2026.4.9
[2026.4.8]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.7...2026.4.8
[2026.4.7]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.6...2026.4.7
[2026.4.6]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.5...2026.4.6
[2026.4.5]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.4...2026.4.5
[2026.4.4]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.3...2026.4.4
[2026.4.3]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.2...2026.4.3
[2026.4.2]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.1...2026.4.2
[2026.4.1]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/compare/2026.4.0...2026.4.1
[2026.4.0]: https://gitlab.ci.csc.fi/sds-dev/sd-connect/sd-connect-s3-migrate/-/releases/2026.4.0
