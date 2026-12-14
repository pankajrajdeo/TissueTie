# Releasing

For a maintainer. A release puts one version on PyPI (`pip install tissuetie`) and archives the same code on Zenodo, which gives
it a DOI. Nothing in this page needs a stored password or token: PyPI trusts the release workflow of this repository directly.

## Two kinds of version

- **0.1.0** is the code that produced the numbers in the paper. It is the first commit of the public repository. It has a
  GitHub release, so that Zenodo archives exactly that code, and it is not on PyPI. The release workflow does not run for it,
  because that commit has no workflow file.
- **0.1.1 and later** go to PyPI and get their own Zenodo version. Version 0.1.1 gives the same results as 0.1.0 on Linux and
  macOS and adds Windows support.

PyPI never lets a version number be used twice, even after a deletion. A release that fails after the upload gets the next
number.

## One time, by the repository owner

Both steps are web pages that only the owner can do. Do them before the first release.

### A. Zenodo

This must be done before a GitHub release is published. Zenodo archives only the releases published after the repository is switched on.

1. Go to https://zenodo.org and log in with GitHub ("Log in", then "Log in with GitHub", then authorise). If you already have a
   Zenodo account, open the profile menu, choose "Linked accounts" and connect GitHub there.
2. Open the profile menu in the header and choose "GitHub".
3. Choose "Sync now".
4. Find `pankajrajdeo/TissueTie` in the list and switch its slider on. Refresh the page and check that it shows as connected.

From then on every published GitHub release of that repository is archived. Zenodo reads the metadata from `CITATION.cff`
(title, authors, version, licence, keywords, date released). Add an ORCID or an affiliation to the author entry there when
you want them on the record.

### B. PyPI

1. Create an account at https://pypi.org and switch on two-factor authentication in the account settings.
2. Open "Your account", then "Publishing" in the sidebar. Use the account page, not a project page: the project does not exist
   yet.
3. Under "Add a new pending publisher", choose the GitHub tab and enter exactly:

   | Field | Value |
   | --- | --- |
   | PyPI project name | `tissuetie` |
   | Owner | `pankajrajdeo` |
   | Repository name | `TissueTie` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

4. Click "Add".

A pending publisher does not reserve the name. If someone else registers `tissuetie` first, the pending publisher stops
working, so do the first release soon after. The first successful upload creates the project and turns the pending publisher
into an ordinary trusted publisher.

Optional, on GitHub: the environment `pypi` is created by the first workflow run. To make the upload wait for a person, open
the repository's "Settings", then "Environments", then `pypi`, and add required reviewers.

## For every release

1. **Version.** Set `__version__` in `src/tissuetie/__init__.py`. It is the only place the version is written; `pyproject.toml`
   reads it.
2. **Changelog.** In `CHANGELOG.md` add a heading with the version and list what changed. Say whether results change.
3. **Citation file.** In `CITATION.cff` set `version` and set `date-released` to the day of the release (`YYYY-MM-DD`). Check
   it: `pip install cffconvert`, then `cffconvert --validate`.
4. **BibTeX.** In the Citing section of `README.md` check that the title and the year still match `CITATION.cff`.
5. **Test and build locally.**

   ```
   python -m pytest -q -p no:cacheprovider tests
   python tools/package_web.py --build
   python -m pip install build twine
   python tools/build_dist.py
   ```

   `tools/build_dist.py` is the script the workflows run. It builds the sdist and the wheel from a copy of the tree, pins the
   links in the packaged README to the tag, and fails with a plain message when the wheel lacks the review app, when a file
   carries the wrong version, when `twine check --strict` fails, when the sdist holds benchmark data or a file over 5 MB, or
   when the wheel does not install into a fresh environment and run `tissuetie demo` and the first `align` command to a
   verdict. Files are written to `dist/`.
6. **Commit** the changes and get the commit onto `main` of https://github.com/pankajrajdeo/TissueTie. The maintainers who
   keep a private development repository make the public commit from it with `tools/build_release_tree.py --update`.
7. **Wait for the `tests` workflow** on that commit. Its `package` job runs `tools/build_dist.py` exactly as the release will;
   it uploads nothing. Do not release a commit whose `package` job failed.
8. **Publish the GitHub release.** On the repository page choose "Releases", then "Draft a new release", create the tag
   `v<version>` (for example `v0.1.1`) on `main`, give it a title and notes (the changelog entry), and click "Publish release".
   With the command line: `gh release create v0.1.1 --title "TissueTie 0.1.1" --notes-file NOTES.md --target main`.
   Two things start at once:
   - the `release` workflow: the `build` job builds the review app, runs `tools/build_dist.py` (which refuses the build when
     the tag is not `v` plus the version in the source) and stores `dist/` as an artifact; the `publish` job, which runs only for
     a release, in the environment `pypi`, takes the artifact and uploads it to PyPI with trusted publishing;
   - Zenodo, which archives the release and creates a version record.
9. **Verify PyPI.** Open https://pypi.org/project/tissuetie/ and check the version, the README with its pictures and the links.
   Then in a new environment: `pip install "tissuetie[app]"`, `tissuetie demo DEMO` and the first command it prints.
10. **Verify Zenodo.** Open the profile menu, choose "GitHub" and select the repository. The release is listed with a DOI once
    Zenodo has processed it, which can take a while. A failed release shows its errors there. Check the title, authors,
    version and licence on the record.
11. **Add the DOI.** Zenodo gives each version a DOI and the project one more that always points to the latest version (the
    concept DOI). Use the concept DOI for citing the software. Add it to `CITATION.cff` as `doi:`, put it in the BibTeX entry and
    add the badge Zenodo shows to the top of `README.md`. Commit it to `main`. It belongs to the next release's archive, not
    to the one just made.

## When the paper is published

Once the paper is published, add a `preferred-citation` block for the article to `CITATION.cff` (type `article`, with its
authors, title, journal, year, volume, pages and DOI), so that GitHub's "Cite this repository" button points to the article. Then replace the software BibTeX in the Citing section of `README.md` by the
article's entry, keep the software DOI beside it, and check the file with `cffconvert --validate`.

## The first release, in order

1. Owner: step A (Zenodo) and step B (PyPI).
2. Publish the GitHub release `v0.1.0` on the first commit of the public repository (`0fb13bd`), marked as not the latest
   release: `gh release create v0.1.0 --target FULL_HASH --latest=false`, where `FULL_HASH` is the 40 character hash of `0fb13bd`. Nothing goes to PyPI. Check
   that Zenodo archived it.
3. Get the commit with version 0.1.1 onto `main`, wait for its `package` job, then follow steps 8 to 11 above for `v0.1.1`.

## If something fails

- **The `build` job fails:** nothing was uploaded. Fix the cause on `main`, delete the GitHub release and its tag
  (`gh release delete v0.1.1 --cleanup-tag`) and publish again. Zenodo has already archived the first attempt, and a published
  Zenodo record is permanent, so say so in the new release notes. Steps 5 and 7 are there to prevent this.
- **The `publish` job fails with a trusted publisher error:** compare the five values in step B with the repository, the
  workflow file name and the environment name, letter for letter.
- **The upload succeeded and the package is wrong:** on PyPI "yank" the release, fix, and release the next version number.
