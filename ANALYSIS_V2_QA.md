# Analysis V2 team QA

Use the same approved site image pack, image order, and attribution for both versions. Keep synthetic comparisons labelled **illustrative**. Do not treat a mock response as evidence of live model quality.

## Five checks for each result

- [ ] Every cited image ID exists in the uploaded pack; the location cue points to something a teammate can find.
- [ ] Visible evidence supports the claim; a single-view claim says it has one-image support, and conflicting views are noted.
- [ ] Interpretation is separated from what is unknown or needs field review.
- [ ] Each recommendation cites a diagnosis and that diagnosis's underlying finding IDs.
- [ ] There are no unsupported measurements, percentages, traffic counts, coordinates, or confirmed uses.

## V1 versus V2 comparison — same site pack

| Item | V1 | V2 | Reviewer note |
| --- | --- | --- | --- |
| Site pack and capture dates |  | Same pack |  |
| First useful finding and image ID |  |  |  |
| One incorrect or overconfident claim |  |  |  |
| Location cue and uncertainty |  |  |  |
| Diagnosis → recommendation evidence chain |  |  |  |
| Field check still needed |  |  |  |

Record the prompt file changed, first output, error found, revised wording, and verified result in the PR change log described in `README.md`.

## Short presentation outline

1. Site pack and evidence limits: show image IDs and attribution.
2. One V1 mistake: point to the unsupported or vague claim.
3. Team change: name the module prompt or validator change and why it addresses that mistake.
4. One V2 example: show visible evidence, location cue, evidence tag, cross-check, and a linked recommendation.
5. Remaining field verification and the reviewed design proposal. If using the bundled synthetic case, label every comparison **illustrative**.
