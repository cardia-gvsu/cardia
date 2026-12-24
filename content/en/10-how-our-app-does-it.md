---
module: 10
title: How our app does it
summary: Every step of Cardia's analysis, how it was tested, and its limits.
minutes: 15
tracks: [no-biology, student, researcher]
sources:
  - "Cardia project plan (PLAN.md in the Cardia repository), section 14: the version 2 pipeline, its tests and its known limits."
  - "Ronneberger O, Fischer P, Brox T. U-Net: convolutional networks for biomedical image segmentation. MICCAI 2015. Lecture Notes in Computer Science. 2015;9351:234–241."
  - "He K, Zhang X, Ren S, Sun J. Deep residual learning for image recognition. IEEE Conference on Computer Vision and Pattern Recognition (CVPR). 2016:770–778."
  - "Friedman JH. Greedy function approximation: a gradient boosting machine. Annals of Statistics. 2001;29(5):1189–1232."
reviewed_by: ""
---

::scene{camera="ttc" highlight="infarct"}

## From scans to a number

Cardia takes the scans of a heart's TTC-stained slices and works out how much of each slice, and of the whole heart, is dead. You trace nothing and confirm nothing: the same scan always gives the same number.

Every slice goes through the same steps:

1. read the scan;
2. even out the lighting;
3. decide, pixel by pixel, what each spot is: background, living, dead, border, or not muscle;
4. do step 3 again with two simpler methods, as a check;
5. add the slices up into the whole heart.

:::quiz{type="true-false" answer="false" id="m10-trace"}
Cardia asks you to trace the dead area on each slice before it calculates.
> Cardia is fully automatic. Where it is unsure, it flags the slice instead of asking.
:::

::scene{camera="ttc" labels="none"}

## 1. Reading the scan

The lab scans its slices as **[TIFF](term:tiff)** files, which keep every pixel exactly as the scanner saw it. PNG and JPG work too, but they are marked as unvalidated, because Cardia learned from TIFF scans only.

A file name like `206IS89mg.tif` tells Cardia the heart (206) and the [slice weight](term:slice-weight) (89 mg). The scan's [DPI](term:dpi) turns pixel counts into areas in mm².

## 2. Evening out the lighting

A scanner or lamp never lights the page perfectly evenly: one corner is often a little darker. That could make healthy tissue in the dark corner look different from healthy tissue in the bright one.

So Cardia first finds the paper around the slice, fits a smooth surface to how bright the paper is across the page, and divides it out. Afterwards the paper is the same white everywhere. This is the [lighting correction](term:lighting-correction).

::scene{camera="ttc" highlight="myocardium,lv-cavity,rv-cavity" labels="auto"}

## 3. Five kinds of pixel

Every pixel of the scan is one of five things:

- **background**: the paper, and the holes in the slice, such as the **[left chamber](part:lv-cavity)** and the **[right one](part:rv-cavity)**;
- **living** muscle, stained red;
- **dead** muscle, pale or cream;
- **[border](term:border-tissue)** tissue, usually pale pink, between the two;
- **not muscle**: fat, valves and vessels.

Only living, dead and border tissue count as muscle, and every percentage is a share of that muscle. Paper, holes, fat and valves are left out: they are pale too, and counting them would make healthy hearts look sick.

:::quiz{type="multiple-choice" id="m10-muscle"}
A pale valve sits at the edge of a slice. What does Cardia count it as?
- [ ] Dead muscle, because it is pale
- [x] Not muscle, so it is left out
- [ ] Living muscle
> The infarct percentage is a share of the muscle. Valves, fat and vessels are pale without being dead muscle.
:::

::scene{camera="ttc" highlight="infarct,lv" labels="auto"}

## Method A: a neural network

[Method A](term:method-a) gives the number at the top of every report. It is a **[U-Net](term:u-net)**, a kind of [neural network](term:neural-network) made for medical images. It looks at the slice at several zoom levels at once, so it can use a pixel's surroundings as well as its colour. A pale strip on a valve and a pale strip inside the wall have the same colour; what is around them tells them apart.

The network first learned to see shapes and textures from more than a million everyday photos. Then it was **fine-tuned**: shown the study slices with every pixel already labelled, and corrected each time it was wrong. The app uses the finished network. It never learns from your scans.

For every pixel it gives five probabilities, one per kind. The highest wins. When even the highest is under 0.6, the pixel is [unsure](term:unsure-tissue); if more than 15% of the muscle is unsure, Cardia flags the slice.

## Method B: boosted trees

[Method B](term:method-b) learned from the same labelled slices in a very different way. It describes each pixel with 30 numbers, such as how much red stain it holds, how cream its colour is, how rough its surroundings are and how far it is from the slice's edge. Then **[boosted trees](term:boosted-trees)**, hundreds of small decision trees where each new one corrects the mistakes of those before, turn the 30 numbers into the same five probabilities.

:::quiz{type="multiple-choice" id="m10-ab"}
Methods A and B learned from the same labelled slices. What differs?
- [ ] Method B learns from your scans while you use it
- [x] How they look: A learns for itself what to look for in the picture, B gets 30 chosen numbers per pixel
- [ ] Method B only works on healthy hearts
> Two different kinds of model that agree are more reassuring than one alone. Neither changes after it is trained.
:::

## Method C: a colour rule, as a check

[Method C](term:method-c) is not machine learning. It asks one question of every pixel: **does it hold too little red stain, and lean towards cream?**

The red stain absorbs green light and lets red light through, so Method C compares how much green and how much red comes back. A shadow dims every colour alike, so it leaves that comparison unchanged.

It is there as the score to beat. If a neural network could not do better than three simple cut-offs, there would be no reason to use one.

::scene{camera="ttc" highlight="infarct"}

## Who taught the methods?

To learn, the methods needed slices with every pixel labelled. The best teacher would be an expert tracing each slice by hand. No such tracings of these slices were available, so the 30 slices were traced **by an AI model**, three to five times each. The tracings were then combined.

That sets a limit on what Cardia can claim. Its scores say how well it **agrees with AI-assisted tracing**. They don't prove that it is right.

> A weak spot: tracing should be [blind](term:blinding), and this was only partly so. Earlier results were not shown, but the AI could see a note saying which heart numbers were controls.

## Tested on hearts it had not seen

A student who has seen the exam questions gets a good mark without understanding anything. Models are the same. So each heart was measured by a model trained on **the other seven**, eight times over. This is a [held-out test](term:held-out-test).

Average distance from the tracings, per heart, in [percentage points](term:percentage-points):

- **Method A, the U-Net: 1.8**
- Method B, boosted trees: 2.8
- Method C, the colour rule: 3.6
- one tracing compared with the others: 2.1

So the U-Net is about as close to the tracings as the tracings are to each other.

:::quiz{type="multiple-choice" id="m10-heldout"}
Why was each heart measured by a model that had not trained on it?
- [x] Otherwise the test would only show that the model remembers the heart
- [ ] To make training faster
- [ ] Because the hearts have different weights
> A score on training data is always flattering. Only unseen hearts show what happens with yours.
:::

> Known limits. Eight hearts from one lab is a small test; expect larger errors on scans from elsewhere. The worst heart, 208, read about 6.6 points too high: border and connective tissue were called dead. The U-Net was planned as a comparison only, and was promoted after its first score had been seen; it then got the same full test as the others and won by the rule fixed beforehand. And its lead over the simpler methods, on eight hearts, could still be partly luck.

## Reading the three numbers

The report leads with Method A and shows the others beside it. Under A and B is a [range](term:range): the low end is dead tissue alone, the high end is dead and border tissue together. Whether border tissue is dying or recovering cannot be seen from the stain, so both ends are shown.

On the study slices the three methods stay within 15 points of each other. When they are **30 points or more** apart, Cardia warns you: the slice is unlike the ones it learned from, so check it by eye.

:::quiz{type="multiple-choice" id="m10-three"}
Why does Cardia show three results for every slice?
- [ ] One for each chamber of the heart
- [x] Method A is the result; the other two are a check, and a wide gap is a warning
- [ ] To take the average of the three
> Different methods fail in different ways, so when they are far apart something is wrong with the slice or with a method.
:::

::scene{camera="anterior" anim="slicing"}

## The whole heart

A slice's infarct is its dead area divided by its muscle area. For the whole heart, Cardia combines the slices, weighting each one by its weight, so a heavy slice counts more than a light one. The [dead mass](term:dead-mass) is the dead percentage times the weight, added up.

If a slice weight is missing, Cardia weights the slices by tissue area instead, and says so in the report.

:::quiz{type="fill-blank" id="m10-weight"}
A heart's infarct percentage is the slices' percentages, each weighted by the slice's [[weight|mass|slice weight]].
:::

:::quiz{type="order-steps" id="m10-order2"}
Put Cardia's steps in order.
1. Read the scan, the heart ID and the weight
2. Even out the lighting
3. Decide what every pixel is
4. Check with the two simpler methods
5. Combine the slices into the heart
:::

## What Cardia is, and isn't

Cardia is a research tool for measuring infarcts in TTC-stained guinea pig hearts. It does not diagnose anyone. It agrees with AI-assisted tracings of one lab's slices; no expert has checked those tracings. Every report records the exact versions and model files used, so a result can always be reproduced.
