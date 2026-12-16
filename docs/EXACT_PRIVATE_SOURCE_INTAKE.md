# Exact private source intake

This route lets an operator stage an approved private source snapshot for isolated Runner/Codex review without publishing that source, adding another executor, or granting deployment authority.

The operator creates one private directory containing `intake-manifest.json`, `release-receipt.json`, and `source/`. The manifest must use `skeleton.exact_private_source_intake.v1`, enumerate every permitted source file by relative path and SHA-256, bind the approved snapshot ID, approval reference, release version, canonical source-tree hash, and SHA-256 of the release receipt. The receipt must use `skeleton.exact_private_source_release_receipt.v1`, repeat those bindings, set `source_status` to `approved_exact_snapshot`, and set `deployment_status` to `not_deployed`. Set `privacy_boundary` to `private_source_public_receipt_only` and `deployment_authorized` to `false`.

Compute the tree hash with `core.exact_source_intake.source_tree_sha256({relative_path: file_sha256})`. Then verify locally:

```bash
python scripts/verify_exact_source_intake.py /absolute/private/intake/root
```

Exit 0 emits only a public-safe receipt containing identifiers, hashes, file count, and `not_deployed`. Exit 2 emits one stable blocker reason. The verifier never executes, copies, uploads, or prints source content or private paths. It rejects missing or mismatched receipts, unknown fields, secrets in control data, secret-like allowlist paths, symlinks, path escapes, non-regular files, and hash mismatches.

Only after a verified receipt may Runner/Codex open the returned `allowed_files` inside the private root in an isolated authorized workspace. The allowlist is the complete source boundary; adjacent files remain out of scope. Verification itself does not authorize GitHub transfer, runtime access, build publication, merge, or deployment.

For #5117 / Media #100, no approved private intake is present in this public worktree. They remain blocked until an operator stages the actual approved snapshot and release receipt through this route and verification returns `status=verified`. The single missing prerequisite is that operator-staged approved private intake bundle.
