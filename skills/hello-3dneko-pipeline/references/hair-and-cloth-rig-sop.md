# Hair and cloth rigging

Profile geometry first. Use `hair-craft --mode audit` for hair hygiene and `hair-rebuild --json "<strand control points>" --out "<work>"` for intentional strand reconstruction. For separated strands, map required groups to source shells and supply clear world-space gap segments. Check both preprocessing and the final result with the [shell contract](./closed-loop-retopology.md).

Use `python run_pipeline.py hair-rebuild --input "<hair-only mesh>" --out "<work>"` to recover closed 8-point crescent strands from a BLEND, GLB, or glTF asset with the crown pointing up in Blender. Each welded source shell provides one source group. Substantial branches that share a fused root can produce several strands in the same group. The fitted cross-sections follow the original ribbon widths and directions, with local trimming around protected gaps. The worker checks both the closed meshes and a re-import of the GLB against the same probes and strand IDs before publishing. Find the output IDs in `source_strand_map.json`. Supply `--gap-json` with a JSON object containing `gap_rays` for additional protected segments. Each segment has world-space Blender XYZ arrays `start` and `end` and may have an `id`.

Run `python run_pipeline.py cloth-rig --body "<rigged body>" --garment "<garment>" --out "<work>"`. Check rest fit and weight normalization, then measure clip, penetration, stretch, and collapse in the extreme poses. Diagnose the affected part and joint from their motion. Use an independently re-imported GLB to check attachment, garment coverage, and package contents.

For a quad garment, near-skin chord refinement extends cuts across opposite sides of adjacent quads. Pass the quad source BLEND to retain its polygon layout through fitting. Inspect quad counts in the fitted BLEND and skin weights and deformations in the exported asset.

Use the existing `dojo --exam surgery` activity to practice inspection of occluded geometry before binding. Grade the actual export and archive the scorecard with the relevant QC views.

## Audit layered garments

Once the named garment meshes are in the same scene, measure contact separately from fitting:

```text
python run_pipeline.py cloth-audit --asset layered.blend --layer-pair "Coat:Shirt" --layer-pair "Shirt:Body" --out-json audit.json
```

Each pair is outer mesh object name followed by inner mesh object name. The command only measures penetration; it does not move vertices or alter the input. It runs rest and four stress poses when a humanoid armature is recognized, otherwise rest only. Read `poses` in the JSON to verify the coverage actually achieved. The command returns exit code 1 if penetration exceeds the threshold or the audit cannot run; a measured failure still prints and writes the report.
