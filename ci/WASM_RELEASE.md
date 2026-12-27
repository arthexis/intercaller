# Manual release of the audited browser IDE

The historical prototype workflow remains inactive. This separate workflow
only runs on explicit dispatch from main in arthexis/intercaller. Pushes,
pull requests and tags cannot publish. First review and merge the control
files. The release itself always targets the older audited commit
c68889f4d4f508620cafb597a6993f586877e202. The two checkouts must remain separate.

1. Open Actions → Audited Intercaller Wasm release → Run workflow.
   Select main and **verify**. Leave confirmation empty. The read-only
   job fetches the original reviewed BrowserCC ZIP from Actions run
   51070656394, artifact 17556556868, expires 2027-01-21 according to
   GitHub at review. Confirm retention before running. If missing, stop
   until those exact bytes can be sourced through an approved channel.
   A different compiler, unpinned npm package or new license set requires
   separate review. The job builds the site from that input, not LLVM.
2. Review Chromium results and five SHA-256 values in the job log.
   The pinned ZIP is 39,136,689 bytes. All five files total 48,675,161.
   The comparison covers the entire ZIP, separate matching source and
   CycloneDX files, complete site inventory including licenses, and the
   four-line checksum file. Identical hashes mean the candidate matches
   the previously audited bytes. They are not an owner signature.
   A one-day Actions handoff contains only matching public files.
3. For an approved release dispatch again from main, choose **publish**
   and type exactly `wasm-c68889f4d4f508620cafb597a6993f586877e202`.
   Never enable publication for other events. A missing or incorrect tag
   skips publication even if the build succeeds. Use the job results,
   release URL and final anonymous check as evidence of publication.
   The second dispatch rebuilds independently and checks the same pins.
4. A separate runner obtains this run's handoff and never runs its contents.
   Only this job has contents write. The workflow uses GitHub's ephemeral
   token without any personal key or external service. No release or tag
   may already exist. Verify the five GitHub asset digests in the draft
   before exposing it. A failure can leave a draft. Inspect it first,
   do not retry blindly or overwrite any release. If anonymous verification
   alone failed, run `python3 -I ci/wasm_release.py anonymous` separately.

On an audit mismatch compare site.sha256 first. Check the Debian LLVM
18.1.8-18+b1 toolchain, the exact Emscripten SDK and host headers, then
compare the SBOM and source manifest and finally gzip and ZIP metadata.
The runner image and other host tools may change. Never refresh pins to
silence a difference. Preserve the original pair and require a new audit
for changed bytes. See ../wasm/DISTRIBUTION.md for provenance, retention
and mirror guidance. This workflow does not deploy the site or create
a mirror. Do not present an unsigned checksum as a signature.
