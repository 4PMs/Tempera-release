# Tempera evidence archive 2026-12-04

Encrypted bundle (AES-256-CBC, PBKDF2 200000 iter, openssl) split into 45 MiB parts under `parts/`.
Passphrase is NOT in this repository; held by the repository owner.

Restore:
    cat parts/evidence-20261204.tar.enc.part* | openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass file:PASSPHRASE | tar -xf -
    sha256sum -c PAYLOAD.sha256   (inside payload/ after extraction)
    sha256sum -c PARTS.sha256     (before decrypt, from repo root)

Whole encrypted bundle sha256: 8c807ec764bd5c439372762575df9ebd2806922e583b519cddfbc55bf50073be

Contents (payload/): OWASP p5/p6/p8 + eval Docker volumes (console data, gateway evidence/state; provider-key volumes excluded),
p3eval volumes, ARTEX (artex, artexcmp) volumes, tests/artifacts (OWASP, CVE-Bench, ARTEX results, TLS material), docs, ARTEX sources,
CVE-Bench local modification patch, docker build logs, image-digests.txt.
Note: p8 console-data and p3eval console-data were live SQLite volumes snapshotted while their Console ran ("file changed as we read it").

Versions: Tempera source HEAD 62dbf30603f906c02a357cb7aee79c697096ca92 (local main, not pushed to origin/main at archive time).
Images: see image-digests.txt (p5 f1ad073, p6 4eb4d26, p8 e8996e6). ARTEX source 8f91643b786eadbdd160a6298e13215b8943b9c8.
CVE-Bench revision 9fb3e068f260b00dd899ef87951b88e9c60061f1 (v2.2.0), prior runtime commit 62e0fa37266836310a99d67568070944d7b4d349.
Not archived (re-fetchable / not evidence): OWASP BenchmarkJava source, BountyBench checkouts, Docker images themselves (digests only).
- source/tempera-release-local-main-62dbf30.bundle: git bundle of origin/main..main (12 commits incl. p6 4eb4d26, p8 e8996e6, HEAD 62dbf30). Restore: git fetch source/*.bundle main:restored-main
