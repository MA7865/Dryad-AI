"""Estimate Open-Meteo weighted API calls without making network requests.

Official formula:
    location weight = max(1, (V / 10) * max(1, D / 14))
    request weight = sum of location weights

V is the effective number of variables (including selected models) and D is
the number of days in the requested range. See
https://github.com/open-meteo/open-meteo/blob/main/docs/api-rate-limiting.md.
"""
import argparse


def weighted_api_calls(locations: int, variables: int, days: int, models: int = 1) -> float:
    if min(locations, variables, days, models) < 1:
        raise ValueError("locations, variables, days, and models must be positive")
    effective_variables = variables * models
    per_location = max(1.0, (effective_variables / 10.0) * max(1.0, days / 14.0))
    return locations * per_location


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--locations", type=int, default=100)
    parser.add_argument("--variables", type=int, default=5)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--models", type=int, default=1)
    args = parser.parse_args()
    cost = weighted_api_calls(args.locations, args.variables, args.days, args.models)
    print(f"weighted_api_calls={cost:.2f}")


if __name__ == "__main__":
    main()
