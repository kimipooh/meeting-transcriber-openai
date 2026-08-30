"""Character error rate and deterministic alignment helpers."""


def levenshtein(ref_seq, hyp_seq, with_alignment=False):
    ref, hyp = list(ref_seq), list(hyp_seq)
    n, m = len(ref), len(hyp)
    if with_alignment and n * m > 25000000:
        raise ValueError("alignment matrix is too large; disable alignment")
    if with_alignment:
        matrix = [[0] * (m + 1) for _ in range(n + 1)]
        for i in range(n + 1):
            matrix[i][0] = i
        for j in range(m + 1):
            matrix[0][j] = j
        for i in range(1, n + 1):
            for j in range(1, m + 1):
                matrix[i][j] = min(
                    matrix[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]),
                    matrix[i - 1][j] + 1,
                    matrix[i][j - 1] + 1,
                )
        i, j, alignment = n, m, []
        while i or j:
            if (
                i
                and j
                and ref[i - 1] == hyp[j - 1]
                and matrix[i][j] == matrix[i - 1][j - 1]
            ):
                alignment.append(("equal", ref[i - 1], hyp[j - 1]))
                i -= 1
                j -= 1
            elif i and j and matrix[i][j] == matrix[i - 1][j - 1] + 1:
                alignment.append(("sub", ref[i - 1], hyp[j - 1]))
                i -= 1
                j -= 1
            elif i and matrix[i][j] == matrix[i - 1][j] + 1:
                alignment.append(("del", ref[i - 1], None))
                i -= 1
            else:
                alignment.append(("ins", None, hyp[j - 1]))
                j -= 1
        alignment.reverse()
        distance = matrix[n][m]
    else:
        # Keep distance and operation counts in two rows, retaining O(min(n,m))
        # memory while still providing the public count fields.
        row = [(j, 0, 0, j) for j in range(m + 1)]
        for i, rc in enumerate(ref, 1):
            next_row = [(i, 0, i, 0)]
            for j, hc in enumerate(hyp, 1):
                if rc == hc:
                    candidate = row[j - 1]
                else:
                    prev = row[j - 1]
                    candidate = (prev[0] + 1, prev[1] + 1, prev[2], prev[3])
                prev = row[j]
                deletion = (prev[0] + 1, prev[1], prev[2] + 1, prev[3])
                prev = next_row[-1]
                insertion = (prev[0] + 1, prev[1], prev[2], prev[3] + 1)
                next_row.append(
                    min(candidate, deletion, insertion, key=lambda item: item[0])
                )
            row = next_row
        distance, substitutions, deletions, insertions = row[-1]
        alignment = None
    counts = {"substitutions": 0, "deletions": 0, "insertions": 0}
    if alignment:
        for op, _, _ in alignment:
            if op == "sub":
                counts["substitutions"] += 1
            elif op == "del":
                counts["deletions"] += 1
            elif op == "ins":
                counts["insertions"] += 1
    elif not with_alignment:
        counts = {
            "substitutions": substitutions,
            "deletions": deletions,
            "insertions": insertions,
        }
    result = {
        "reference_chars": n,
        "hypothesis_chars": m,
        "distance": distance,
        "cer": (float(distance) / n if n else None),
        "alignment": alignment,
    }
    result.update(counts)
    if not n:
        result["error"] = "empty reference"
    return result


def format_alignment(alignment, width=60):
    lines = []
    for start in range(0, len(alignment), width):
        block = alignment[start : start + width]
        ref = "".join(a if a is not None else "-" for _, a, _ in block)
        hyp = "".join(b if b is not None else "-" for _, _, b in block)
        marks = "".join(" " if op == "equal" else "^" for op, _, _ in block)
        lines.extend(["REF " + ref, "HYP " + hyp, "    " + marks])
    return "\n".join(lines) + ("\n" if lines else "")
