# Visual inspection evaluation

The classical detector assumes a front-facing kraft cardboard box on a dark background, locked camera orientation, and a horizontal rectangular red, blue, or green label. The box should fill the central three quarters of the frame. The detector checks for visible warm cardboard before scoring color contours. It accepts a label center within 8% of image width and height of the frame center and a long-axis angle within 12°. The candidate areas are 1.2–6.5% of frame area. Position or angle beyond tolerance returns `misplaced_label`. An unconfirmed box or conflicting geometry returns review. A confirmed box with no supported contour in the search region returns `missing_label`.

Capture with a fixed camera and front fixture. Use new sessions across lighting, distance, background, and rotation. Include conforming labels covering all three colors, shifted and tilted labels, missing labels, backgrounds with no box, and ambiguous cases. Use fresh box IDs across splits. Take independent photos after repositioning, including examples on both sides of each tolerance. Initially target at least five sessions, with two for development, one for tuning, and two for the held-out test. Use the development results to set targets before inspecting the test outputs.

Place a CSV beside the image directories. Use unique IDs for capture session and physical box. Exact duplicate file content and cross-split reuse of either ID are rejected. Inspect near-duplicates during annotation, since exact hashing cannot detect them.

```csv
image,session,box,condition,split,color,defect
session01/a.jpg,session01,box01,normal,develop,rojo,ok
session02/b.jpg,session02,box02,dim,tune,sin_etiqueta,missing_label
session03/c.jpg,session03,box03,normal,test,azul,misplaced_label
```

Allowed defect values are `ok`, `missing_label`, `misplaced_label`, and `review`. Colors are the original five classes with `nada` for background.

```powershell
.\.venv-core\Scripts\python.exe -m autopack.evaluate datasets/manifest.csv --split develop --original-model modelos/cajas
.\.venv-core\Scripts\python.exe -m autopack.evaluate datasets/manifest.csv --split test
```

For the comparison, run both detectors on the same split in the legacy environment with the original model. The CNN uses a single-frame 0.80 acceptance rule for offline comparison. The webcam's three-frame stability rule is a separate runtime behavior. The evaluation reports confusion matrices, class precision/recall/F1, coverage, error among covered observations, and latency for decoding-excluded preprocessing and inference. Defect false acceptances use defective samples as denominator. False rejections use conforming samples. Review is excluded from automated accept/reject outcomes. Record the equipment, resolution, and per-condition and per-session context with results.

Synthetic fixture outcomes verify feature behavior. The H5 has been loaded and inferred successfully on one black image. Independent real-image results and final acceptance thresholds remain pending.
