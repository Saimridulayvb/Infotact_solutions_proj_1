"""CLI entry point for training, evaluating, and running AtmoGraph Graph ML predictions."""

import argparse
import json
from pathlib import Path

from graph_ml.config import OUTPUTS_DIR
from graph_ml.inference import (
    load_payload_or_mock,
    predict_disruption,
    simulate_what_if,
)
from graph_ml.train import run_training_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="AtmoGraph Member 3 Graph ML Pipeline")
    parser.add_argument("--train", action="store_true", help="Train and evaluate GCN and GAT models")
    parser.add_argument("--epochs", type=int, default=45, help="Training epochs when --train is set")
    parser.add_argument("--scenarios", type=int, default=90, help="Scenario snapshots to generate")
    parser.add_argument("--predict", action="store_true", help="Run disruption ripple inference")
    parser.add_argument("--input-json", type=str, default=None, help="Path to Member 2 NLP JSON output")
    parser.add_argument("--model", choices=["gat", "gcn", "ensemble"], default="gat", help="Model to use")
    parser.add_argument("--what-if-provider", nargs="*", default=None, help="Provider IDs for what-if simulation")
    parser.add_argument("--what-if-input", nargs="*", default=None, help="Input IDs for what-if simulation")
    parser.add_argument("--what-if-country", nargs="*", default=None, help="Countries for what-if simulation")
    parser.add_argument("--severity", type=float, default=8.0, help="Severity (1-10) for what-if simulation")
    parser.add_argument("--output-dir", type=str, default=str(OUTPUTS_DIR), help="Directory for JSON/CSV exports")
    args = parser.parse_args()

    if not args.train and not args.predict and not any(
        [args.what_if_provider, args.what_if_input, args.what_if_country]
    ):
        args.train = True
        args.predict = True

    if args.train:
        metrics = run_training_pipeline(num_scenarios=args.scenarios, epochs=args.epochs)
        print("Training & evaluation summary:")
        print(json.dumps(metrics, indent=2))

    if any([args.what_if_provider, args.what_if_input, args.what_if_country]):
        overrides = {
            "provider_ids": args.what_if_provider or [],
            "input_ids": args.what_if_input or [],
            "countries": args.what_if_country or [],
            "severity_override": args.severity,
        }
        result = simulate_what_if(
            what_if_overrides=overrides,
            baseline_payload=load_payload_or_mock(args.input_json) if args.input_json else None,
            model_type=args.model,
            export_dir=Path(args.output_dir),
        )
        print("What-if simulation summary:")
        print(json.dumps(result["summary"], indent=2))
        print("Horizon forecasts:", json.dumps(result["horizon_forecasts"], indent=2))
    elif args.predict:
        payload = load_payload_or_mock(args.input_json)
        result = predict_disruption(
            payload=payload,
            model_type=args.model,
            export_dir=Path(args.output_dir),
        )
        print("Prediction summary:")
        print(json.dumps(result["summary"], indent=2))
        print("Horizon forecasts:", json.dumps(result["horizon_forecasts"], indent=2))


if __name__ == "__main__":
    main()
