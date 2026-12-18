from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf


REQUIRED_COLUMNS = [
    "stress_type", "batch_id", "plot_id", "treatment_name", "is_ck", "pot_id",
    "timepoint", "green_ratio", "senescent_ratio",
]
TIMEPOINTS = ["pre", "post", "recovery"]


def _primary_views(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Audit view pairing before excluding optional top photos from statistics."""
    d = df.copy().reset_index(drop=True)
    if "view_angle" not in d.columns:
        d["view_angle"] = "front"
    d["view_angle"] = d["view_angle"].fillna("").astype(str).str.strip().str.lower().replace("", "front")
    if not d["view_angle"].isin(["front", "top"]).all():
        raise ValueError("view_angle must be front or top; blank legacy values mean front.")
    d["stress_type"] = d["stress_type"].fillna("").astype(str).str.strip().str.lower()
    if not d["stress_type"].isin(["drought", "cold", "flood"]).all() or d["stress_type"].nunique() != 1:
        raise ValueError("All views must contain one matching stress_type: drought, cold, or flood.")
    for c in ["batch_id", "pot_id", "plot_id", "treatment_name", "timepoint"]:
        d[c] = d[c].fillna("").astype(str).str.strip()
        if (d[c] == "").any():
            raise ValueError(f"{c} is required for every view.")
    d["timepoint"] = d["timepoint"].str.lower()
    if not d["timepoint"].isin(TIMEPOINTS).all():
        raise ValueError("timepoint must be pre, post, or recovery for every view.")
    keys = d[["batch_id", "pot_id", "timepoint", "view_angle"]].copy()
    for c in keys.columns:
        keys[c] = keys[c].str.casefold()
    if keys.duplicated(keep=False).any():
        raise ValueError("Duplicate rows for batch_id + pot_id + timepoint + view_angle; select one photo per angle.")
    metadata = {}
    phases = {}
    for index, row in d.iterrows():
        pot_key = (str(row["batch_id"]).casefold(), str(row["pot_id"]).casefold())
        identity = (str(row["plot_id"]).casefold(), str(row["treatment_name"]), str(row["is_ck"]))
        if pot_key in metadata and metadata[pot_key] != identity:
            raise ValueError("A stable pot_id changes treatment identity or CK status across views/timepoints.")
        metadata[pot_key] = identity
        key = pot_key + (row["timepoint"],)
        phases.setdefault(key, {})[row["view_angle"]] = index
    coverage = []
    for key, views in phases.items():
        if "front" not in views:
            raise ValueError(f"Top photo requires front for batch/pot/timepoint {key}.")
        row = d.loc[views["front"]]
        coverage.append({"batch_id": row["batch_id"], "pot_id": row["pot_id"],
                         "timepoint": row["timepoint"], "has_top": "top" in views})
    top = d[d["view_angle"] == "top"].copy()
    audit = {"policy": "front_required_top_optional; primary_statistics_use_front_only",
             "input_image_observation_count": int(len(d)), "primary_front_count": int((d["view_angle"] == "front").sum()),
             "supplementary_top_count": int(len(top)), "view_coverage": coverage,
             "supplementary_rows": top.astype(object).where(pd.notna(top), None).to_dict(orient="records")}
    return d[d["view_angle"] == "front"].copy(), audit


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(missing)}")
    df, view_audit = _primary_views(df)
    for c in ["green_ratio", "senescent_ratio"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["is_ck"] = pd.to_numeric(df["is_ck"], errors="coerce").fillna(0).astype(int)
    if "qc_flag" not in df.columns:
        df["qc_flag"] = 0
    df["qc_flag"] = pd.to_numeric(df["qc_flag"], errors="coerce").fillna(0).astype(int)
    if "replicate" not in df.columns:
        df["replicate"] = ""
    df["replicate"] = df["replicate"].fillna("").astype(str)
    df["timepoint"] = df["timepoint"].astype(str).str.strip().str.lower()
    df["stress_type"] = df["stress_type"].astype(str).str.strip().str.lower()
    bad_stress = ~df["stress_type"].isin(["drought", "cold", "flood"])
    if bad_stress.any():
        raise ValueError(f"Unsupported stress_type values: {sorted(df.loc[bad_stress, 'stress_type'].unique())}")
    if df["stress_type"].nunique() != 1:
        raise ValueError("Run one stress_type at a time; do not pool drought, cold, and flood data.")
    flood = df["stress_type"].iloc[0] == "flood"
    if flood:
        if "survival_rate" in df.columns:
            df["primary_value"] = pd.to_numeric(df["survival_rate"], errors="coerce")
        elif {"primary_value", "primary_metric"}.issubset(df.columns) and (
            df["primary_metric"].fillna("").astype(str).str.strip().str.lower() == "survival_rate"
        ).all():
            df["primary_value"] = pd.to_numeric(df["primary_value"], errors="coerce")
        else:
            raise ValueError("Flood requires count-derived survival_rate or primary_value labeled survival_rate.")
        if not df["primary_value"].between(0.0, 1.0).all():
            raise ValueError("Flood survival_rate must be numeric and within [0, 1] for every front row.")
        df["primary_metric"] = "survival_rate"
    elif "primary_value" not in df.columns:
        df["primary_value"] = df["senescent_ratio"]
        df["primary_metric"] = "senescent_ratio"
    else:
        df["primary_value"] = pd.to_numeric(df["primary_value"], errors="coerce")
        if "primary_metric" not in df.columns:
            df["primary_metric"] = "senescent_ratio"
    if df["primary_value"].isna().any():
        raise ValueError("primary_value must be numeric for every row.")
    if flood:
        df["direction"] = "higher_is_better"
    elif "direction" not in df.columns:
        df["direction"] = df["stress_type"].map({"flood": "higher_is_better", "drought": "lower_is_better", "cold": "lower_is_better"})
    df["direction"] = df["direction"].astype(str).str.strip().str.lower()
    for c in ["batch_id", "plot_id", "treatment_name", "pot_id"]:
        df[c] = df[c].astype(str).str.strip()
    if df[["green_ratio", "senescent_ratio"]].isna().any().any():
        raise ValueError("green_ratio and senescent_ratio must be numeric.")
    bad = ~df["timepoint"].isin(TIMEPOINTS)
    if bad.any():
        raise ValueError(f"Unsupported timepoints: {sorted(df.loc[bad, 'timepoint'].unique())}")
    dup = df.duplicated(["batch_id", "pot_id", "timepoint"], keep=False)
    if dup.any():
        raise ValueError("Duplicate rows for batch_id + pot_id + timepoint.")
    df.attrs["view_audit"] = view_audit
    return df


def _pot_endpoints(df: pd.DataFrame):
    counts = df.groupby(["batch_id", "pot_id"])["timepoint"].nunique()
    if (counts < 3).any():
        return None
    p = df.pivot_table(
        index=["stress_type", "batch_id", "plot_id", "treatment_name", "is_ck", "pot_id", "qc_flag"],
        columns="timepoint",
        values="primary_value",
        aggfunc="mean",
    ).reset_index()
    missing = [c for c in TIMEPOINTS if c not in p.columns]
    if missing or p[TIMEPOINTS].isna().any().any():
        return None
    p = p.rename(columns={"recovery": "recovery_primary"})
    damage_sign = -1.0 if p["stress_type"].iloc[0] == "flood" else 1.0
    p["immediate_damage_pp"] = (p["post"] - p["pre"]) * damage_sign * 100.0
    p["recovery_gain_pp"] = (p["post"] - p["recovery_primary"]) * damage_sign * 100.0
    p["recovery_index"] = np.where(
        p["immediate_damage_pp"] > 0,
        p["recovery_gain_pp"] / p["immediate_damage_pp"],
        np.nan,
    )
    return p


def _batch_treatment_metrics(df: pd.DataFrame) -> pd.DataFrame:
    agg = df.groupby(
        ["stress_type", "direction", "batch_id", "plot_id", "treatment_name", "is_ck", "timepoint"],
        as_index=False,
    ).agg(primary_mean=("primary_value", "mean"), n=("primary_value", "size"))
    wide = agg.pivot_table(
        index=["stress_type", "direction", "batch_id", "plot_id", "treatment_name", "is_ck"],
        columns="timepoint",
        values="primary_mean",
        aggfunc="mean",
    ).reset_index()
    missing = [c for c in TIMEPOINTS if c not in wide.columns]
    if missing:
        raise ValueError(f"Each batch-treatment must contain all timepoints; missing: {missing}")
    wide = wide.rename(columns={"pre": "pre_primary", "post": "post_primary", "recovery": "recovery_primary"})
    n_min = agg.groupby(["stress_type", "batch_id", "plot_id"], as_index=False)["n"].min().rename(columns={"n": "n_pots"})
    wide = wide.merge(n_min, on=["stress_type", "batch_id", "plot_id"], how="left")
    ck = wide[wide["is_ck"] == 1].set_index("batch_id")
    rows = []
    for r in wide.itertuples(index=False):
        ck_post = float(ck.loc[r.batch_id, "post_primary"]) if r.batch_id in ck.index else np.nan
        ck_rec = float(ck.loc[r.batch_id, "recovery_primary"]) if r.batch_id in ck.index else np.nan
        damage_sign = -1.0 if r.stress_type == "flood" else 1.0
        damage = (float(r.post_primary) - float(r.pre_primary)) * damage_sign * 100.0
        gain = (float(r.post_primary) - float(r.recovery_primary)) * damage_sign * 100.0
        rows.append({
            "stress_type": r.stress_type,
            "direction": r.direction,
            "batch_id": r.batch_id,
            "plot_id": r.plot_id,
            "treatment_name": r.treatment_name,
            "is_ck": int(r.is_ck),
            "n_pots": int(r.n_pots),
            "pre_primary": float(r.pre_primary),
            "post_primary": float(r.post_primary),
            "recovery_primary": float(r.recovery_primary),
            "immediate_damage_pp": damage,
            "recovery_gain_pp": gain,
            "recovery_index": gain / damage if damage > 0 else np.nan,
            "post_relative_ck_pct": (float(r.post_primary) / ck_post - 1.0) * 100.0 if ck_post and not np.isnan(ck_post) else np.nan,
            "recovery_relative_ck_pct": (float(r.recovery_primary) / ck_rec - 1.0) * 100.0 if ck_rec and not np.isnan(ck_rec) else np.nan,
            "qc_excluded_pots": int(((df["batch_id"] == r.batch_id) & (df["plot_id"] == r.plot_id) & (df["qc_flag"] == 1)).sum()),
        })
    t = pd.DataFrame(rows)
    t["sort_primary"] = np.where(t["stress_type"] == "flood", -t["recovery_primary"], t["recovery_primary"])
    t["rank_primary"] = t.groupby("batch_id")["sort_primary"].rank(method="min").astype(int)
    t["rank_immediate_damage"] = t.groupby("batch_id")["immediate_damage_pp"].rank(method="min").astype(int)
    return t.sort_values(["batch_id", "rank_primary", "plot_id"]).reset_index(drop=True)


def _cross_batch_summary(t: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rank_matrix = t.pivot(index="plot_id", columns="batch_id", values="rank_primary")
    metric_matrix = t.pivot(index="plot_id", columns="batch_id", values="recovery_primary")
    names = t.drop_duplicates("plot_id").set_index("plot_id")["treatment_name"]
    rows = []
    for plot_id in sorted(rank_matrix.index):
        ranks = rank_matrix.loc[plot_id].dropna()
        recs = metric_matrix.loc[plot_id].dropna()
        rows.append({
            "plot_id": plot_id,
            "treatment_name": names.loc[plot_id],
            "batch_count": int(len(ranks)),
            "rank_min": int(ranks.min()),
            "rank_max": int(ranks.max()),
            "rank_range": int(ranks.max() - ranks.min()),
            "mean_rank": float(ranks.mean()),
            "top3_count": int((ranks <= 3).sum()),
            "top3_frequency": float((ranks <= 3).mean()),
            "primary_mean": float(recs.mean()),
            "primary_min": float(recs.min()),
            "primary_max": float(recs.max()),
        })
    summary = pd.DataFrame(rows).sort_values(["mean_rank", "plot_id"]).reset_index(drop=True)
    pair_rows = []
    batches = sorted(rank_matrix.columns)
    for i in range(len(batches)):
        for j in range(i + 1, len(batches)):
            a, b = batches[i], batches[j]
            common = rank_matrix[[a, b]].dropna()
            rho = float(stats.spearmanr(common[a], common[b]).statistic) if len(common) >= 3 else np.nan
            top_a = set(rank_matrix[a][rank_matrix[a] <= 3].index)
            top_b = set(rank_matrix[b][rank_matrix[b] <= 3].index)
            pair_rows.append({
                "batch_a": a, "batch_b": b, "n_common_treatments": int(len(common)),
                "spearman_rank": rho, "top3_overlap": int(len(top_a & top_b)),
                "top3_same": bool(top_a == top_b),
            })
    pairs = pd.DataFrame(pair_rows)
    rel = t.pivot(index="plot_id", columns="batch_id", values="recovery_relative_ck_pct")
    higher_is_better = bool((t["direction"].iloc[0] == "higher_is_better") if "direction" in t.columns else False)
    if higher_is_better:
        direction = rel.apply(lambda row: int((row.dropna() > 0).sum()), axis=1).rename("batches_better_than_ck").reset_index()
    else:
        direction = rel.apply(lambda row: int((row.dropna() < 0).sum()), axis=1).rename("batches_better_than_ck").reset_index()
    direction["batch_count"] = rel.notna().sum(axis=1).values
    better_count = direction["batches_better_than_ck"]
    compared_count = direction["batch_count"]
    direction["direction_consistent"] = (compared_count > 0) & (
        (better_count == 0) | (better_count == compared_count)
    )
    return summary, pairs, direction


def _batch_effect_model(pot: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    d = pot.rename(columns={"recovery_primary": "endpoint"}).copy()
    d = d[["batch_id", "treatment_name", "endpoint", "qc_flag"]]
    d = d[d["qc_flag"] == 0].dropna()
    if d["batch_id"].nunique() < 2 or d["treatment_name"].nunique() < 2:
        return pd.DataFrame(), {"status": "SKIPPED", "reason": "Need at least 2 batches and 2 treatments."}
    d["treatment_name"] = d["treatment_name"].astype(str)
    d["batch_id"] = d["batch_id"].astype(str)
    additive_formula = "endpoint ~ C(treatment_name) + C(batch_id)"
    interaction_formula = "endpoint ~ C(treatment_name) * C(batch_id)"
    additive = smf.ols(additive_formula, data=d).fit()
    interaction = smf.ols(interaction_formula, data=d).fit()
    rss0 = float(np.sum(additive.resid ** 2))
    rss1 = float(np.sum(interaction.resid ** 2))
    df0 = int(additive.df_resid)
    df1 = int(interaction.df_resid)
    df_diff = max(df0 - df1, 1)
    if rss1 > 0 and df1 > 0:
        f_stat = max((rss0 - rss1), 0.0) / df_diff / (rss1 / df1)
        p_value = float(stats.f.sf(f_stat, df_diff, df1))
    else:
        f_stat = np.nan
        p_value = np.nan
    levels = sorted(d["treatment_name"].unique())
    ref = "CK" if "CK" in levels else levels[0]
    model_text = f'endpoint ~ C(treatment_name, Treatment("{ref}")) + C(batch_id)'
    model = smf.ols(model_text, data=d).fit()
    rows = []
    for level in levels:
        if level == ref:
            estimate = 0.0
            ci_low = ci_high = 0.0
            p = np.nan
        else:
            term = f'C(treatment_name, Treatment("{ref}"))[T.{level}]'
            if term not in model.params:
                continue
            estimate = float(model.params[term])
            ci = model.conf_int().loc[term]
            ci_low, ci_high = float(ci.iloc[0]), float(ci.iloc[1])
            p = float(model.pvalues[term])
        rows.append({
            "treatment_name": level, "estimate_vs_reference": estimate,
            "ci95_low": ci_low, "ci95_high": ci_high, "p_value": p, "reference": ref,
        })
    out = pd.DataFrame(rows)
    info = {
        "status": "OK",
        "formula_additive": additive_formula,
        "formula_interaction": interaction_formula,
        "interaction_F": float(f_stat) if not np.isnan(f_stat) else None,
        "interaction_df_num": int(df_diff),
        "interaction_df_den": int(df1),
        "interaction_p": p_value if not np.isnan(p_value) else None,
        "pooling_recommendation": "POOL_WITH_CAVEAT" if (not np.isnan(p_value) and p_value >= 0.05) else "DO_NOT_POOL",
        "r2_additive": float(additive.rsquared),
        "r2_interaction": float(interaction.rsquared),
        "n_observations": int(len(d)),
        "n_batches": int(d["batch_id"].nunique()),
        "note": "With only 2-3 batches, inferential CIs are exploratory; do not treat the interaction p-value as definitive.",
    }
    return out, info


def _write_report(out_dir: Path, summary: pd.DataFrame, pairs: pd.DataFrame, model_info: dict, t: pd.DataFrame, issues: list[str], view_audit: dict) -> None:
    status = "PASS" if len(issues) == 0 and t["batch_id"].nunique() >= 2 else "BLOCKED"
    lines = [
        "# Batch Stress Analysis Report", "",
        f"- Status: **{status}**",
        f"- Stress type: {t['stress_type'].iloc[0]}",
        "- Primary ranks compare the measured recovery endpoint within each batch.",
        "- Baseline changes and concurrent CK differences are reported separately from the primary rank.",
        f"- Ranking direction: {t['direction'].iloc[0]}",
        f"- Batches: {t['batch_id'].nunique()}",
        f"- Treatments: {t['plot_id'].nunique()}",
        f"- Batch-treatment rows: {len(t)}",
        f"- Pot-level observations: {int(t['n_pots'].sum())}", "",
        f"- Primary front-view image observations: {view_audit['primary_front_count']}",
        f"- Optional top-view observations excluded from primary statistics: {view_audit['supplementary_top_count']}",
        "- Additional views do not increase biological replication.", "",
        "## Batch ranking summary", "",
        "| Treatment | Batches | Mean rank | Rank range | Top-3 frequency |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in summary.itertuples(index=False):
        lines.append(f"| {r.treatment_name} | {r.batch_count} | {r.mean_rank:.2f} | {r.rank_range} | {r.top3_frequency:.2f} |")
    lines += ["", "## Pairwise batch consistency", "", "| Batch A | Batch B | Spearman rho | Top-3 overlap | Same top 3 |", "|---|---|---:|---:|---|"]
    for r in pairs.itertuples(index=False):
        lines.append(f"| {r.batch_a} | {r.batch_b} | {r.spearman_rank:.3f} | {r.top3_overlap} | {r.top3_same} |")
    lines += ["", "## Batch effect model", "", f"```json\n{json.dumps(model_info, ensure_ascii=False, indent=2)}\n```", ""]
    if issues:
        lines += ["## Issues", ""] + [f"- {x}" for x in issues] + [""]
    lines += ["## Interpretation guardrails", "", "- Two to three batches are useful for screening but do not establish a final universal threshold.", "- If treatment-by-batch interaction is material, report batch-specific rankings instead of one pooled ranking.", "- Keep raw values and CK-relative effects together.", "- Use expert blind scoring before claiming a final resistance grade."]
    (out_dir / "batch_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(input_path: Path, output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(input_path, encoding="utf-8-sig")
    df = _normalize(raw)
    view_audit = df.attrs["view_audit"]
    issues: list[str] = []
    if df["batch_id"].nunique() < 2:
        issues.append("Only one batch is present; P0-B cross-batch inference is not yet possible.")
    for batch, g in df.groupby("batch_id"):
        if not (g["is_ck"] == 1).any():
            issues.append(f"Batch {batch} has no CK.")
        for ph in TIMEPOINTS:
            if not (g["timepoint"] == ph).any():
                issues.append(f"Batch {batch} lacks timepoint {ph}.")
    primary = df[df["qc_flag"] == 0].copy()
    if primary.empty:
        raise ValueError("All rows were excluded by qc_flag.")
    pot = _pot_endpoints(primary)
    t = _batch_treatment_metrics(primary)
    summary, pairs, direction = _cross_batch_summary(t)
    if pot is None:
        model_out = pd.DataFrame()
        model_info = {"status": "SKIPPED", "reason": "Pot IDs are not stable across timepoints; cross-batch means are available, but pot-level batch-effect modeling is unavailable."}
    else:
        model_out, model_info = _batch_effect_model(pot)

    df.to_csv(output_dir / "batch_normalized_input.csv", index=False, encoding="utf-8-sig")
    top_rows = view_audit.pop("supplementary_rows")
    pd.DataFrame(top_rows, columns=list(raw.columns) if "view_angle" in raw.columns else list(raw.columns) + ["view_angle"]).to_csv(
        output_dir / "batch_supplementary_views.csv", index=False, encoding="utf-8-sig")
    (output_dir / "batch_view_audit.json").write_text(json.dumps(view_audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if pot is not None:
        pot.to_csv(output_dir / "batch_pot_endpoints.csv", index=False, encoding="utf-8-sig")
    t.to_csv(output_dir / "batch_batch_treatment_metrics.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(output_dir / "batch_cross_batch_summary.csv", index=False, encoding="utf-8-sig")
    pairs.to_csv(output_dir / "batch_pairwise_spearman.csv", index=False, encoding="utf-8-sig")
    direction.to_csv(output_dir / "batch_ck_direction.csv", index=False, encoding="utf-8-sig")
    model_out.to_csv(output_dir / "batch_adjusted_treatment_effects.csv", index=False, encoding="utf-8-sig")
    (output_dir / "batch_model_info.json").write_text(json.dumps(model_info, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_report(output_dir, summary, pairs, model_info, t, issues, view_audit)
    (output_dir / "batch_issues.json").write_text(json.dumps(issues, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if not issues else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-batch comparison of rice abiotic stress survey endpoints.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    return run(args.input, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
