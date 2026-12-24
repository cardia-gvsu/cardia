# Cardia v2 model comparison

Every score is on hearts the model never saw. "Gap" is the average distance per heart, in points, between the method's dead % and the AI-assisted tracings'. It measures agreement with those tracings, not accuracy against an expert.

**Product by the plan's rule: U-Net, fine-tuned.**

| Method | Gap, dead | 95% range over hearts | Worst heart | Gap, dead + border | Dead overlap, infarct hearts (Dice) |
| --- | --- | --- | --- | --- | --- |
| U-Net, fine-tuned | 1.8 | 0.7 to 3.3 | 6.6 | 2.7 | 0.877 |
| One tracing against the others | 2.1 | 1.4 to 2.8 | 3.5 | 3.8 | 0.899 |
| Average of the two | 2.4 | 1.2 to 4.2 | 8.3 | 3.3 | 0.866 |
| Frozen DINOv3 + small trained layer | 2.5 | 1.1 to 4.1 | 7.1 | 2.9 | 0.849 |
| Whole procedure (candidate chosen inside training) | 2.7 | 1.3 to 4.2 | 7.1 | 2.9 | 0.857 |
| Trees on stain, colour and texture | 2.8 | 1.4 to 4.7 | 8.9 | 3.1 | 0.865 |
| Colour rule, refitted (no ML) | 3.6 | 1.6 to 5.7 | 8.5 | 5.0 | 0.832 |
| Cardia v1 Method C (no ML) | 7.1 | 2.9 to 11.9 | 18.5 |  | 0.791 |
| Cardia v1 Method B | 19.6 | 15.3 to 22.9 | 23.4 |  | 0.679 |
| Cardia v1 Method A | 21.8 | 16.4 to 26.3 | 29.9 |  | 0.636 |

Extra attempt, added after the first results were seen: the U-Net was planned as a comparison with one seed. Here it has 5 seeds and is judged by the same rule as the planned candidates.

v1 methods report no border class. Their overlap uses the shipped masks, which had seen every heart, so it flatters them.

## Dead % per heart

| Heart | Tracings | Trees on stain, colour and texture | Frozen DINOv3 + small trained layer | Average of the two | Whole procedure (candidate chosen inside training) | Colour rule, refitted (no ML) | U-Net, fine-tuned | Cardia v1 Method A | Cardia v1 Method B | Cardia v1 Method C (no ML) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 108 | 4.9 | 7.3 | 6.0 | 6.5 | 6.0 | 5.2 | 5.8 | 21.8 | 21.1 | 6.6 |
| 109 | 0.7 | 0.8 | 1.2 | 0.9 | 1.2 | 0.4 | 0.7 | 6.7 | 7.0 | 0.5 |
| 119 | 6.2 | 9.5 | 6.4 | 7.8 | 7.8 | 7.5 | 8.8 | 24.9 | 25.0 | 10.7 |
| 129 | 7.7 | 6.2 | 6.1 | 6.2 | 6.2 | 5.3 | 7.2 | 34.2 | 31.1 | 8.8 |
| 206 | 54.7 | 57.2 | 52.5 | 56.2 | 56.2 | 59.3 | 56.3 | 81.2 | 77.4 | 66.5 |
| 207 | 51.5 | 52.6 | 53.7 | 54.2 | 54.2 | 59.9 | 53.1 | 81.4 | 74.7 | 66.6 |
| 208 | 40.9 | 49.8 | 48.0 | 49.2 | 48.0 | 49.4 | 47.5 | 64.6 | 64.2 | 59.4 |
| 210 | 25.9 | 23.6 | 31.3 | 28.1 | 31.3 | 23.1 | 26.6 | 52.1 | 48.7 | 30.1 |

## When the photo changes

| Method | Change | Average move in dead % (points) | Tissue that changed class |
| --- | --- | --- | --- |
| Average of the two | 8% darker | 0.08 | 0.5% |
| Average of the two | mirrored | 0.53 | 2.8% |
| Average of the two | shadow on one side | 0.29 | 1.2% |
| Average of the two | upside down | 0.86 | 4.4% |
| Average of the two | warmer colours | 0.25 | 0.8% |
| Frozen DINOv3 + small trained layer | 8% darker | 0.13 | 0.5% |
| Frozen DINOv3 + small trained layer | mirrored | 1.09 | 4.7% |
| Frozen DINOv3 + small trained layer | shadow on one side | 0.43 | 1.1% |
| Frozen DINOv3 + small trained layer | upside down | 1.91 | 7.4% |
| Frozen DINOv3 + small trained layer | warmer colours | 0.19 | 0.6% |
| Trees on stain, colour and texture | 8% darker | 0.06 | 0.8% |
| Trees on stain, colour and texture | mirrored | 0.06 | 2.4% |
| Trees on stain, colour and texture | shadow on one side | 0.47 | 2.3% |
| Trees on stain, colour and texture | upside down | 0.08 | 3.2% |
| Trees on stain, colour and texture | warmer colours | 0.47 | 1.4% |
| U-Net, fine-tuned | 8% darker | 0.07 | 0.5% |
| U-Net, fine-tuned | mirrored | 0.13 | 0.7% |
| U-Net, fine-tuned | shadow on one side | 0.28 | 1.2% |
| U-Net, fine-tuned | upside down | 0.19 | 1.0% |
| U-Net, fine-tuned | warmer colours | 0.14 | 0.7% |
