# Overfitting and regularization

A model overfits when it memorizes noise in the training set and performs worse on validation data.

## Common remedies
- L2 weight decay penalizes large weights.
- Dropout randomly disables neurons during training.
- Early stopping halts training when the validation loss stops improving.
- More data and data augmentation usually help more than any trick.

Always compare training and validation curves before changing the architecture.
