# Team A notes

Hyperparameter search for the classifier:
- Random search over learning rate (1e-5 to 1e-2, log scale) beat grid search with the same budget.
- Best run: learning rate 3e-4, batch size 64, weight decay 0.01, validation F1 0.87.
- TODO: try cosine learning-rate schedule and label smoothing.
