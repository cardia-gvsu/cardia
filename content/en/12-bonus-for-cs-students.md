---
module: 12
title: Bonus for CS students
summary: Pixels, colour, boosted trees, neural networks and honest testing, hands on.
minutes: 15
tracks: [student]
sources:
  - "Gonzalez RC, Woods RE. Digital Image Processing, 4th edition. Pearson, New York, 2018."
  - "Friedman JH. Greedy function approximation: a gradient boosting machine. Annals of Statistics. 2001;29(5):1189–1232."
  - "Ronneberger O, Fischer P, Brox T. U-Net: convolutional networks for biomedical image segmentation. MICCAI 2015. Lecture Notes in Computer Science. 2015;9351:234–241."
  - "Varma S, Simon R. Bias in error estimation when using cross-validation for model selection. BMC Bioinformatics. 2006;7:91."
  - "Dice LR. Measures of the amount of ecologic association between species. Ecology. 1945;26(3):297–302."
  - "Bland JM, Altman DG. Statistical methods for assessing agreement between two methods of clinical measurement. Lancet. 1986;1(8476):307–310."
reviewed_by: ""
---

::scene{camera="ttc" labels="none"}

## A slice is a grid of numbers

A scan is a grid of pixels, and each pixel is three numbers: how much red, green and blue light the scanner saw, from 0 to 255 in an 8-bit image. A slice scanned at 600 [dpi](term:dpi) has 600 pixels per inch, so each pixel is about 0.042 mm wide and covers about 0.0018 mm². Counting pixels times that area gives areas in mm².

Everything Cardia does is arithmetic on those grids. This module walks through the main ideas, so you can read the engine's code (`engine/ttc_pipeline/`) and know what each step is for.

:::quiz{type="fill-blank" id="m12-dpi"}
At 600 dpi, one inch of slice is [[600]] pixels wide.
:::

::scene{camera="ttc" highlight="infarct" labels="none"}

## Colour as light absorbed

RGB is how a scanner sees. Living, stained muscle and pale, dead muscle differ mostly in **how much red stain** they hold, and in RGB that is mixed up with brightness.

Cardia converts each channel to **[optical density](term:optical-density)**: minus the logarithm of the share of light that came back. In optical density, stain adds up: twice the stain, twice the number. The red stain (formazan) absorbs green light and hardly any red, so

`stain = OD(green) − OD(red)`

A shadow takes the same share of light from every channel, which adds the same amount to every optical density. The subtraction cancels it. That one line is most of [Method C](term:method-c).

:::quiz{type="multiple-choice" id="m12-od"}
Why does OD(green) − OD(red) not change under a shadow?
- [x] The shadow adds the same amount to both, so it cancels
- [ ] Shadows have no colour, so the scanner ignores them
- [ ] The scanner removes shadows
> Dimming multiplies every channel by the same factor, and a logarithm turns that into adding the same constant.
:::

::scene{camera="ttc" highlight="myocardium,lv-cavity" labels="auto"}

## Masks and morphology

A **mask** is a grid of true and false, one per pixel: "is this dead?". Masks are cleaned with **morphology**, operations that grow or shrink the true areas with a small round brush:

- **erosion** shrinks them, and removes specks smaller than the brush;
- **dilation** grows them, and closes gaps narrower than the brush;
- an **opening** (erode, then dilate) removes specks and keeps the big shapes;
- a **closing** (dilate, then erode) fills small gaps, such as glare, and keeps the outline;
- **filling holes** turns every enclosed false area true. Comparing before and after finds the holes themselves, such as the **[chambers](part:lv-cavity)**.

:::quiz{type="match" id="m12-morph"}
Match each operation with what it does to a mask.
- Erosion = Shrinks shapes; removes small specks
- Dilation = Grows shapes; closes narrow gaps
- Opening = Removes specks, keeps the big shapes
- Closing = Fills small gaps, keeps the outline
:::

::scene{camera="ttc" highlight="infarct,myocardium" labels="auto"}

## Trees that correct each other

A **decision tree** asks a series of yes-or-no questions about a pixel ("is there little stain?", "is it close to the edge?") and ends at an answer. One deep tree learns its training pixels too well, noise included.

**[Boosted trees](term:boosted-trees)** are many small trees grown one after another. Each new tree is trained on what the trees so far still get wrong, and adds a small correction. The sum of all the corrections becomes the probabilities.

[Method B](term:method-b) boosts trees on 30 numbers per pixel: stain, cream colour and darkness at five neighbourhood sizes, how much they vary nearby, how the stain compares with the rest of the slice, and the distance from the slice's edge. People chose those numbers. The trees only decide how to use them.

:::quiz{type="true-false" answer="true" id="m12-boost"}
In boosting, each new tree is trained on the mistakes of the trees before it.
> That is the difference from a random forest, whose trees are grown independently and then vote.
:::

## A network that chooses its own features

A **[neural network](term:neural-network)** for images slides small filters over the picture. Early layers find edges and colours; deeper layers combine them into larger patterns. Nobody chooses the filters: training adjusts millions of numbers to make fewer mistakes.

A **[U-Net](term:u-net)** has two halves. The first shrinks the picture step by step, trading detail for context. The second enlarges it back to full size, and at each step gets the matching detail from the first half through a shortcut. So every pixel is judged with both its fine detail and its wide surroundings.

Thirty slices are far too few to train millions of numbers from nothing. [Method A](term:method-a) uses three tricks:

- **transfer learning**: its first half (a ResNet-34) had already learned from more than a million everyday photos, and only needed fine-tuning;
- **augmentation**: every training picture was flipped, turned and recoloured at random, so the network could not memorise it;
- **test-time averaging**: the app shows it the slice and three mirror images, and averages the four answers.

:::quiz{type="match" id="m12-tricks"}
Match each trick with what it does.
- Transfer learning = Starts from a network that already sees shapes
- Augmentation = Varies the training pictures so they can't be memorised
- Test-time averaging = Averages the answers for mirrored copies
:::

::scene{camera="ttc" labels="none"}

## Testing without fooling yourself

Pixels from the same heart look alike. If some are used for training and others for testing, the test is an exam with leaked questions. So the split must be **by heart**: train on seven, test on the eighth, and repeat until each heart has been the test once. This is **leave-one-heart-out**, a kind of [held-out test](term:held-out-test).

There is a second, quieter leak. If you try ten settings and report the best test score, you have used the test to choose. **Nested** testing prevents it: the settings are chosen with a second leave-one-out loop inside the seven training hearts, and the eighth heart is touched only once.

Cardia's test plan, including the rule for picking the winner, was written down before the first score. The one change made afterwards, promoting the U-Net from comparison to candidate, is reported with the results.

:::quiz{type="multiple-choice" id="m12-leak"}
You have 30 slices from 8 hearts. Which split gives an honest score?
- [ ] Put random pixels of every slice in the test set
- [ ] Put random slices in the test set
- [x] Put whole hearts in the test set
> Slices of one heart share its stain, scanner and damage. A model that has seen one of them has a head start on the others.
:::

::scene{camera="ttc" highlight="infarct"}

## Measuring agreement

To know how good a method is, compare it with tracings, pixel by pixel and number by number. (Cardia's were made with AI, so its scores measure agreement, not truth.)

- the **Dice score** compares two masks: twice their overlap divided by their total size, from 0 (no overlap) to 1 (identical);
- a **Bland–Altman plot** compares two methods' numbers: for every heart it plots the difference against the average, showing any bias and how far apart the methods can be.

Correlation alone is not enough: two methods can correlate perfectly while one always reads 10 points higher. That is why Cardia's reports and tests compare its numbers with reference measurements directly.

:::quiz{type="fill-blank" id="m12-dice"}
Two identical masks have a Dice score of [[1|1.0|one]].
:::
