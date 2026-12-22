import numpy as np
from scipy.stats import wilcoxon

# Results using full schema and retrieved schema
full = np.array([44.23, 52.09, 53.80, 33.50])
ret = np.array([50.20, 55.87, 56.80, 36.14])

# Perform Wilcoxon signed-rank test
statistic, p_value = wilcoxon(full, ret)

# Print results
print("Wilcoxon signed-rank test")
print(f"Test Statistic: {statistic}")
print(f"P-Value: {p_value}")

# Interpretation
alpha = 0.05
if p_value < alpha:
    print("Reject the null hypothesis: significant difference.")
else:
    print("Fail to reject the null hypothesis: no significant difference.")