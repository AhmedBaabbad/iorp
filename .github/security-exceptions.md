# Dependency advisory review (2026-12-23, SEC-DEP-002)

## Python

| ID | Package | Decision and evidence | Exit / review |
|---|---|---|---|
| [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) | Pillow 13.0.0 | No patched release on [PyPI](https://pypi.org/project/pillow/) as of 2026-12-23. Integer division or modulo in ImageMath can crash a worker. Uploads reach Pillow in `backend/app/core/files.py:109-158` for decoding, EXIF orientation, resizing, quantization and encoding. The application neither invokes ImageMath nor accepts arithmetic expressions. No path to the affected operations was found. CI ignores only this advisory for Pillow. | Review by **2026-12-30** or immediately on a fix or a change introducing ImageMath. Upgrade both locks and remove the CI ignore when fixed. |
| [CVE-2026-85394](https://github.com/advisories/GHSA-3qf3-8w2g-rqmx) | python-jose 3.5.0 | Renewed early (previous review due 2026-12-31). [PyPI](https://pypi.org/pypi/python-jose/3.5.0/json) lists no fixed release. In backend/app/core/security.py both signing and verification use the configured server secret and pin HS256. No caller supplies a verification key or selects an algorithm. | Review by **2027-01-18** or immediately on a fix or key-handling change. A PyJWT migration needs a separate code review. |
| PYSEC-2026-1325 | ecdsa 0.19.2 | Timing attack on P-256 signing; not used by IORP (transitive of python-jose). | Goes with python-jose |

**Resolved on 2026-12-23** (SEC-DEP-002). Both locks move pypdf from 6.21.4
to [7.2.0](https://pypi.org/project/pypdf/7.2.0/) for
[GHSA-vxwm-8m4v-3m2w](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w).
The renderer counts pages in PDFs returned by Gotenberg using `PdfReader`.

**Resolved on 2026-12-19** (SEC-DEP-001, previous review due 2026-11-15). Both locks move
Starlette from 0.52.1 to [1.11.1](https://pypi.org/pypi/starlette/1.11.1/json)
for PYSEC-2026-249 (multipart), PYSEC-2026-161 and PYSEC-2026-248 (Host),
and PYSEC-2026-2280 and PYSEC-2026-2281 (Windows). The project cap was
raised because [FastAPI 0.143.1](https://pypi.org/pypi/fastapi/0.143.1/json)
already permits Starlette >=0.46.0. CI still ignores these five historical
IDs alongside the two active exceptions above. Remove the obsolete ignores
in a separate CI change. No new IDs were added.

## JavaScript

**Closed on 2026-12-19** (previous review due before 2026-12-17).
GitHub [withdrew GHSA-fc5q-39xc-vjpf / CVE-2026-112366](https://github.com/advisories/GHSA-fc5q-39xc-vjpf)
on 2026-11-18 because it was not a security issue. The production npm audit
reported zero findings. No version change or renewed risk acceptance is needed.

The existing gate still recognizes the former exception only for
`next-intl 4.13.1 → @parcel/watcher 2.5.6 → picomatch 4.0.5` at
`node_modules/@parcel/watcher/node_modules/picomatch`. Its original scope
was the development/build extractor with repository-controlled ignore globs.
Retire that rule and its tests in a separate CI change. Until then,
`.github/scripts/npm_audit_gate.py` blocks other high and all critical
findings, invalid reports, unresolved dependencies and audit failures.

The previously recorded Next/postcss/sharp/source-map-js findings were fixed on
2026-11-04; see `docs/verification/SECURITY_DEPENDENCY_UPDATE_2026-11-04.md`.
The older architecture review is historical, not an exemption for those packages.
