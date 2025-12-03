#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
from pathlib import Path
import pandas as pd
import numpy as np

def as_pct(x):
    return f"{100.0 * x:.1f}%"

def load_df(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)

    # Normalize columns (tolerant gegen fehlende Felder)
    def num(col):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan
    def flag(col):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
        else:
            df[col] = 0
    def text(col):
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str)
        else:
            df[col] = ""

    # Flags
    for c in ["pt_won_before_bus","used_bus_access","used_bus_egress","bus_only_used"]:
        flag(c)

    # Distances (m)
    for c in ["access_walk_m","egress_walk_m"]:
        num(c)

    # Times (s) + improvement %
    for c in ["acc_best_s","egr_best_s","pre_bus_total_s","final_total_s","improvement_pct"]:
        num(c)

    # Reasons
    for c in ["bus_access_reason","bus_egress_reason","bus_only_reason"]:
        text(c)

    # dispatch_time → hour
    if "dispatch_time" in df.columns:
        # erwartetes Format "HH:MM"
        hh = pd.to_numeric(df["dispatch_time"].astype(str).str.split(":").str[0], errors="coerce")
        df["dispatch_hour"] = hh
    else:
        df["dispatch_hour"] = np.nan

    # Derived
    df["bus_used_any"] = ((df["used_bus_access"] == 1) | (df["used_bus_egress"] == 1) | (df["bus_only_used"] == 1)).astype(int)
    df["improvement_s"] = (df["pre_bus_total_s"] - df["final_total_s"]).clip(lower=0)

    return df

def percent(n, d):
    return (n / d) if d > 0 else 0.0

def describe_series(s: pd.Series):
    s = s.dropna()
    if s.empty:
        return {"count": 0}
    q = s.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
    return {
        "count": int(s.shape[0]),
        "min": float(s.min()),
        "p25": float(q.loc[0.25]),
        "median": float(q.loc[0.5]),
        "p75": float(q.loc[0.75]),
        "p95": float(q.loc[0.95]),
        "max": float(s.max()),
        "mean": float(s.mean()),
        "std": float(s.std(ddof=1)) if s.shape[0] > 1 else 0.0,
    }

def main():
    ap = argparse.ArgumentParser(description="Analyze dispatch_summary.csv")
    ap.add_argument("--path", type=Path, default=Path("code/data_output/dispatch_summary.csv"))
    ap.add_argument("--outdir", type=Path, default=Path("code/data_output/analytics"))
    args = ap.parse_args()

    args.outdir.mkdir(parents=True, exist_ok=True)

    df = load_df(args.path)
    n = len(df)

    # Guards
    if n == 0:
        print("Keine Daten in dispatch_summary.csv.")
        return

    # Splits
    df_pt_win = df[df["pt_won_before_bus"] == 1]
    df_walk_win = df[df["pt_won_before_bus"] == 0]

    # === 20 Analysen ===
    analyses = []

    # 1) Anzahl Orders
    analyses.append(("Total Orders", n))

    # 2) Anteil: PT gewann vor Bus
    analyses.append(("% PT gewann (before bus)", as_pct(percent(len(df_pt_win), n))))

    # 3) Anteil: Bus wurde insgesamt genutzt (irgendeine Form)
    analyses.append(("% Bus genutzt (any)", as_pct(percent(df["bus_used_any"].sum(), n))))

    # 4) PT-Fälle: % Access-Bus, % Egress-Bus, % Access+Egress
    if len(df_pt_win) > 0:
        acc_rate = percent((df_pt_win["used_bus_access"] == 1).sum(), len(df_pt_win))
        egr_rate = percent((df_pt_win["used_bus_egress"] == 1).sum(), len(df_pt_win))
        both_rate = percent(((df_pt_win["used_bus_access"] == 1) & (df_pt_win["used_bus_egress"] == 1)).sum(), len(df_pt_win))
        analyses.append(("% PT-Fälle mit Bus-Access", as_pct(acc_rate)))
        analyses.append(("% PT-Fälle mit Bus-Egress", as_pct(egr_rate)))
        analyses.append(("% PT-Fälle mit Access+Egress", as_pct(both_rate)))
    else:
        analyses.extend([
            ("% PT-Fälle mit Bus-Access", "n/a"),
            ("% PT-Fälle mit Bus-Egress", "n/a"),
            ("% PT-Fälle mit Access+Egress", "n/a"),
        ])

    # 5) Fußweg-Fälle: % Bus-only genutzt
    if len(df_walk_win) > 0:
        bus_only_rate = percent((df_walk_win["bus_only_used"] == 1).sum(), len(df_walk_win))
        analyses.append(("% Fußweg-Fälle mit Bus-only", as_pct(bus_only_rate)))
    else:
        analyses.append(("% Fußweg-Fälle mit Bus-only", "n/a"))

    # 6) Verbesserung (Sekunden) – nur Fälle mit Busnutzung
    df_bus_used = df[df["bus_used_any"] == 1]
    if len(df_bus_used) > 0:
        desc_imp_s = describe_series(df_bus_used["improvement_s"])
        analyses.append(("Verbesserung s (mean/median/max)", f"{desc_imp_s.get('mean',0):.1f} / {desc_imp_s.get('median',0):.1f} / {desc_imp_s.get('max',0):.1f}"))
        analyses.append(("Verbesserung % (mean/median/max)", f"{df_bus_used['improvement_pct'].mean():.1f}% / {df_bus_used['improvement_pct'].median():.1f}% / {df_bus_used['improvement_pct'].max():.1f}%"))
    else:
        analyses.extend([
            ("Verbesserung s (mean/median/max)", "n/a"),
            ("Verbesserung % (mean/median/max)", "n/a"),
        ])

    # 7) Anteil „keine Verbesserung“ trotz Busversuch (im Prinzip 0, aber zur Kontrolle)
    no_gain_rate = percent((df["improvement_s"] <= 1e-9).sum(), n)
    analyses.append(("% keine Verbesserung (gesamt)", as_pct(no_gain_rate)))

    # 8) Access-Reason-Verteilung (Top 3)
    if "bus_access_reason" in df.columns:
        top_acc = df["bus_access_reason"].replace("", np.nan).dropna().value_counts().head(3)
        analyses.append(("Top Access-Reasons", ", ".join([f"{k}:{v}" for k,v in top_acc.items()]) if not top_acc.empty else "—"))
    else:
        analyses.append(("Top Access-Reasons", "n/a"))

    # 9) Egress-Reason-Verteilung (Top 3)
    if "bus_egress_reason" in df.columns:
        top_egr = df["bus_egress_reason"].replace("", np.nan).dropna().value_counts().head(3)
        analyses.append(("Top Egress-Reasons", ", ".join([f"{k}:{v}" for k,v in top_egr.items()]) if not top_egr.empty else "—"))
    else:
        analyses.append(("Top Egress-Reasons", "n/a"))

    # 10) Bus-only-Reason-Verteilung (Top 3)
    if "bus_only_reason" in df.columns:
        top_only = df["bus_only_reason"].replace("", np.nan).dropna().value_counts().head(3)
        analyses.append(("Top Bus-only-Reasons", ", ".join([f"{k}:{v}" for k,v in top_only.items()]) if not top_only.empty else "—"))
    else:
        analyses.append(("Top Bus-only-Reasons", "n/a"))

    # 11) Access-Walk-Distanz-Statistik (m)
    analyses.append(("Access-Walk m (count/median/p95/max)",
                     lambda d=describe_series(df["access_walk_m"]): f"{d.get('count',0)}/{d.get('median',0):.0f}/{d.get('p95',0):.0f}/{d.get('max',0):.0f}"))

    # 12) Egress-Walk-Distanz-Statistik (m)
    analyses.append(("Egress-Walk m (count/median/p95/max)",
                     lambda d=describe_series(df["egress_walk_m"]): f"{d.get('count',0)}/{d.get('median',0):.0f}/{d.get('p95',0):.0f}/{d.get('max',0):.0f}"))

    # 13) Anteil: Access-Walk > 1000 m
    analyses.append(("% Access-Walk >1000m", as_pct(percent((df["access_walk_m"] > 1000).sum(), df["access_walk_m"].notna().sum())) if df["access_walk_m"].notna().any() else "0.0%"))

    # 14) Anteil: Egress-Walk > 1000 m
    analyses.append(("% Egress-Walk >1000m", as_pct(percent((df["egress_walk_m"] > 1000).sum(), df["egress_walk_m"].notna().sum())) if df["egress_walk_m"].notna().any() else "0.0%"))

    # 15) Bus-Nutzung nach Stunde (max + min)
    if df["dispatch_hour"].notna().any():
        by_h = df.groupby("dispatch_hour")["bus_used_any"].mean().fillna(0)
        if not by_h.empty:
            hi_h = int(by_h.idxmax()); lo_h = int(by_h.idxmin())
            analyses.append(("Bus-Usage Peak-Hour", f"{hi_h:02d}h -> {as_pct(by_h.loc[hi_h])}"))
            analyses.append(("Bus-Usage Low-Hour", f"{lo_h:02d}h -> {as_pct(by_h.loc[lo_h])}"))
        else:
            analyses.extend([("Bus-Usage Peak-Hour", "n/a"), ("Bus-Usage Low-Hour", "n/a")])
    else:
        analyses.extend([("Bus-Usage Peak-Hour", "n/a"), ("Bus-Usage Low-Hour", "n/a")])

    # 16) Durchschnittliche finale Reisezeit (s) nach Nutzungsart
    def mask(name):
        if name == "none":
            return (df["bus_used_any"] == 0)
        if name == "access_only":
            return (df["used_bus_access"] == 1) & (df["used_bus_egress"] == 0)
        if name == "egress_only":
            return (df["used_bus_access"] == 0) & (df["used_bus_egress"] == 1)
        if name == "access_egress":
            return (df["used_bus_access"] == 1) & (df["used_bus_egress"] == 1)
        if name == "bus_only":
            return (df["bus_only_used"] == 1)
        return pd.Series(False, index=df.index)

    buckets = ["none","access_only","egress_only","access_egress","bus_only"]
    means = {b: float(df.loc[mask(b), "final_total_s"].mean()) if mask(b).any() else float("nan") for b in buckets}
    analyses.append(("Finale Reisezeit Ø (s) je Nutzungsart", ", ".join([f"{b}:{means[b]:.1f}" if not np.isnan(means[b]) else f"{b}:n/a" for b in buckets])))

    # 17) Top-5 größte Verbesserungen (s)
    top5 = df.sort_values("improvement_s", ascending=False).head(5)[["order_id","improvement_s","improvement_pct"]]
    analyses.append(("Top-5 Verbesserungen (s, %)", "; ".join([f"{int(r.order_id)}:{r.improvement_s:.1f}s({r.improvement_pct:.1f}%)" for _, r in top5.iterrows()]) if not top5.empty else "—"))

    # 18) Anteil: Bus genutzt aber <1% Verbesserung
    if len(df_bus_used) > 0:
        low_gain = percent((df_bus_used["improvement_pct"] < 1.0).sum(), len(df_bus_used))
        analyses.append(("% Bus genutzt mit <1% Gain", as_pct(low_gain)))
    else:
        analyses.append(("% Bus genutzt mit <1% Gain", "n/a"))

    # 19) Mittelwerte acc_best_s / egr_best_s (nur wenn vorhanden)
    if df["acc_best_s"].notna().any():
        analyses.append(("acc_best_s Ø / max (s)", f"{df['acc_best_s'].mean():.1f} / {df['acc_best_s'].max():.1f}"))
    else:
        analyses.append(("acc_best_s Ø / max (s)", "n/a"))
    if df["egr_best_s"].notna().any():
        analyses.append(("egr_best_s Ø / max (s)", f"{df['egr_best_s'].mean():.1f} / {df['egr_best_s'].max():.1f}"))
    else:
        analyses.append(("egr_best_s Ø / max (s)", "n/a"))

    # 20) Konsistenzcheck: final_total_s ≤ pre_bus_total_s
    inconsistent = (df["final_total_s"] > df["pre_bus_total_s"] + 1e-9).sum()
    analyses.append(("Inkonsistenzen (final > pre_bus)", int(inconsistent)))

    # --- Ausgabe ---
    print("\n=== dispatch_summary: 20 Analysen ===")
    idx = 1
    for name, val in analyses:
        if callable(val):  # lazy descriptor
            val = val()
        print(f"{idx:02d}. {name}: {val}")
        idx += 1

    # --- Optional: CSV-Exports für tiefergehende Checks ---
    # Bus-Usage nach Stunde
    if df["dispatch_hour"].notna().any():
        by_hour = (df.groupby("dispatch_hour")
                     .agg(orders=("order_id","count"),
                          bus_used_rate=("bus_used_any","mean"),
                          mean_impr_pct=("improvement_pct","mean"))
                     .reset_index())
        by_hour.to_csv(args.outdir / "bus_usage_by_hour.csv", index=False)

    # Reason-Verteilungen
    if "bus_access_reason" in df.columns:
        df["bus_access_reason"].value_counts(dropna=False).to_csv(args.outdir / "access_reasons.csv")
    if "bus_egress_reason" in df.columns:
        df["bus_egress_reason"].value_counts(dropna=False).to_csv(args.outdir / "egress_reasons.csv")
    if "bus_only_reason" in df.columns:
        df["bus_only_reason"].value_counts(dropna=False).to_csv(args.outdir / "bus_only_reasons.csv")

    # Top-Verbesserungen
    df.sort_values("improvement_s", ascending=False).head(100).to_csv(args.outdir / "top_improvements.csv", index=False)

if __name__ == "__main__":
    main()
