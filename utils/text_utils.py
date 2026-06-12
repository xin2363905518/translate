def levenshtein_similarity(a: str, b: str) -> float:
    """归一化 Levenshtein 相似度，1.0 表示完全相同，0.0 表示完全不同。"""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0

    max_len = 200
    a = a[:max_len]
    b = b[:max_len]
    n = max(len(a), len(b))

    prev_row = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr_row = [i + 1]
        for j, cb in enumerate(b):
            cost = 0 if ca == cb else 1
            curr_row.append(min(
                curr_row[j] + 1,
                prev_row[j + 1] + 1,
                prev_row[j] + cost,
            ))
        prev_row = curr_row

    return 1.0 - (prev_row[-1] / n)


def is_empty_or_noise(text: str) -> bool:
    if not text or not text.strip():
        return True
    cleaned = text.strip()
    if len(cleaned) < 2:
        return True
    alpha_chars = sum(1 for c in cleaned if c.isalnum())
    if alpha_chars == 0:
        return True
    return False
