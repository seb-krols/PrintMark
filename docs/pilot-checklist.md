# First print test of 0.10

One page for the first prints with 0.10. Underside labels and 3D labels are made in different
ways, so test both; passing one says nothing about the other. Photograph every label next to
a card with its test number and keep the files. **Stop at the first failed box.**

## A. Underside label from PrusaSlicer

Use the MK4IS or MK3S with a `… + BaseMark` print preset. BaseMark's Overview must say
**Ready to stamp**.

- [ ] Export `examples\basemark-coupon.stl` (in the BaseMark folder) with the label at 4 mm
      and 2 layers. The notice says *Stamped PLA*.
- [ ] In PrusaSlicer's G-code Viewer, layers 1–2 show empty letters with a wall around each,
      and layer 3 closes over them.
- [ ] Print it. From below, two people read the label without being told what it says.
- [ ] The letters are open, not filled with strands, and nothing shows on the top side.
- [ ] Repeat at 3 layers, then at 3 mm text. Note the smallest size that reads well.
- [ ] Repeat the best one in PETG.

## B. 3D label through OrcaSlicer

- [ ] In BaseMark open **3D editor → Open 3D editor** and load the same coupon or a simple
      block at least 15 mm high.
- [ ] Click a vertical side. Set the text to `B80`, 6 mm high and 0.4 mm deep, recessed.
- [ ] **Review job**, then download the editable master and the Orca export.
- [ ] Open the Orca export in OrcaSlicer, choose the printer, filament and process, and slice.
      The preview shows the letters in the side wall, including the holes in *B*, *8* and *0*.
- [ ] Print it next to an unmarked copy, without supports on the labelled side.
- [ ] Two people read it correctly, the holes in the letters are there, and the wall behind
      the text is closed.
- [ ] Only then try 4 mm text, a curved surface and raised text, one change at a time.

## C. Record

Write each print into a copy of [lab-results.csv](../examples/lab-results.csv): version,
slicer, printer, nozzle, layer height, material, text height, depth, result and photo name.
The [lab test plan](lab-validation.md) has the full matrix for after these pass.
