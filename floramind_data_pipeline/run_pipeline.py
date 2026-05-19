"""Run the full FloraMind data pipeline end-to-end from one starting input."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
import time
import traceback
from dataclasses import dataclass
from typing import Any, Callable

from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

for component_dir in (
    'plant_list',
    'taxonomy',
    'images',
    'care',
    'safety',
    'geography',
    'floramind',
    'aliases',
    'merge',
):
    path = os.path.join(PROJECT_ROOT, component_dir)
    if path not in sys.path:
        sys.path.insert(0, path)

from plant_list.curate_plant_list import curate  # noqa: E402
from taxonomy.fetch_powo import run as run_taxonomy  # noqa: E402
from images.fetch_images import run as run_images  # noqa: E402
from care.fetch_care import run as run_care  # noqa: E402
from safety.scrape_aspca import run as run_safety  # noqa: E402
from geography.enrich_geography import run as run_geography  # noqa: E402
from floramind.enrich_floramind import run as run_floramind  # noqa: E402
from aliases.build_aliases import run as run_aliases  # noqa: E402
from merge.merge_validate import run as run_merge  # noqa: E402


STAGES = (
    'curate',
    'taxonomy',
    'images',
    'care',
    'safety',
    'geography',
    'floramind',
    'aliases',
    'merge',
)


def _utc_now() -> str:
    return dt.datetime.utcnow().replace(microsecond=0).isoformat() + 'Z'


def _safe_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as file:
        json.dump(payload, file, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def _result_stats(result: Any) -> str:
    if isinstance(result, list):
        return f'rows={len(result)}'
    if isinstance(result, tuple):
        chunks: list[str] = []
        for idx, item in enumerate(result):
            if isinstance(item, list):
                chunks.append(f'item{idx}_rows={len(item)}')
            elif isinstance(item, dict):
                chunks.append(f'item{idx}_keys={len(item)}')
            else:
                chunks.append(f'item{idx}_type={type(item).__name__}')
        return ', '.join(chunks)
    if isinstance(result, dict):
        return f'keys={len(result)}'
    return f'type={type(result).__name__}'


@dataclass
class PipelineConfig:
    input_path: str
    skip_curation: bool = False
    strict_curation: bool = False
    only_missing: bool = False
    plant_id: str | None = None
    start_from: str = 'curate'
    end_at: str = 'merge'

    taxonomy_input: str = os.path.join(PROJECT_ROOT, 'plant_list', 'plant_list.json')
    images_output: str = os.path.join(PROJECT_ROOT, 'images', 'image_index.json')
    care_output: str = os.path.join(PROJECT_ROOT, 'care', 'care_data.json')
    safety_lookup_output: str = os.path.join(PROJECT_ROOT, 'safety', 'aspca_lookup.json')
    safety_output: str = os.path.join(PROJECT_ROOT, 'safety', 'safety.json')
    geography_output: str = os.path.join(PROJECT_ROOT, 'geography', 'geography.json')
    floramind_output: str = os.path.join(PROJECT_ROOT, 'floramind', 'floramind_fields.json')
    floramind_validation_output: str = os.path.join(PROJECT_ROOT, 'floramind', 'validation_report.json')
    aliases_output: str = os.path.join(PROJECT_ROOT, 'aliases', 'aliases.json')
    merge_output_final: str = os.path.join(PROJECT_ROOT, 'final_data.json')
    merge_output_aliases: str = os.path.join(PROJECT_ROOT, 'final_aliases.json')
    merge_output_validation: str = os.path.join(PROJECT_ROOT, 'final_validation_report.json')

    trefle_token: str | None = None
    perenual_key: str | None = None
    anthropic_api_key: str | None = None
    rebuild_safety_lookup: bool = False
    skip_safety_test_gate: bool = False
    skip_perenual: bool = False
    skip_6c: bool = False
    skip_aliases_claude: bool = False
    strict_merge_inputs: bool = False

    image_max_attempts: int = 3
    image_min_width: int = 600
    image_min_height: int = 600
    floramind_batch_size_6a: int = 4
    floramind_batch_size_6b_global: int = 10

    run_log_path: str = os.path.join(PROJECT_ROOT, 'pipeline_run.log')
    run_summary_path: str = os.path.join(PROJECT_ROOT, 'pipeline_run_summary.json')


class PipelineOrchestrator:
    """Run the full workflow with per-stage logging and failure summaries."""

    def __init__(self, config: PipelineConfig):
        self.config = config
        self.logger = self._build_logger(config.run_log_path)
        self.stage_reports: list[dict[str, Any]] = []

    @staticmethod
    def _build_logger(log_path: str) -> logging.Logger:
        logger = logging.getLogger('floramind_pipeline')
        logger.setLevel(logging.INFO)
        logger.handlers = []
        formatter = logging.Formatter('%(asctime)s %(levelname)s %(message)s')

        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        file_handler = logging.FileHandler(log_path, mode='a', encoding='utf-8')
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

        return logger

    def _stage_enabled(self, stage: str) -> bool:
        start_idx = STAGES.index(self.config.start_from)
        end_idx = STAGES.index(self.config.end_at)
        idx = STAGES.index(stage)
        return start_idx <= idx <= end_idx

    def _record_stage(
        self,
        *,
        stage: str,
        status: str,
        started_at: str,
        finished_at: str,
        duration_seconds: float,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.stage_reports.append(
            {
                'stage': stage,
                'status': status,
                'started_at': started_at,
                'finished_at': finished_at,
                'duration_seconds': round(duration_seconds, 3),
                'details': details or {},
            }
        )

    def _run_stage(
        self,
        *,
        stage: str,
        func: Callable[..., Any],
        kwargs: dict[str, Any],
    ) -> Any:
        if not self._stage_enabled(stage):
            self.logger.info('STAGE SKIP [%s]: outside start/end window', stage)
            self._record_stage(
                stage=stage,
                status='skipped',
                started_at=_utc_now(),
                finished_at=_utc_now(),
                duration_seconds=0.0,
                details={'reason': 'outside_start_end_window'},
            )
            return None

        started_at = _utc_now()
        tic = time.perf_counter()
        self.logger.info('STAGE START [%s]', stage)
        self.logger.info('STAGE PARAMS [%s]: %s', stage, kwargs)

        try:
            result = func(**kwargs)
        except Exception as exc:
            toc = time.perf_counter()
            finished_at = _utc_now()
            self.logger.exception('STAGE FAIL [%s]: %s', stage, exc)
            self._record_stage(
                stage=stage,
                status='failed',
                started_at=started_at,
                finished_at=finished_at,
                duration_seconds=(toc - tic),
                details={'error': f'{exc.__class__.__name__}: {exc}'},
            )
            raise

        toc = time.perf_counter()
        finished_at = _utc_now()
        stats = _result_stats(result)
        self.logger.info('STAGE END [%s]: %s, elapsed=%.2fs', stage, stats, toc - tic)
        self._record_stage(
            stage=stage,
            status='completed',
            started_at=started_at,
            finished_at=finished_at,
            duration_seconds=(toc - tic),
            details={'result': stats},
        )
        return result

    def _write_summary(self, *, status: str, error: str | None = None) -> None:
        payload = {
            'status': status,
            'generated_at': _utc_now(),
            'config': {
                'input_path': self.config.input_path,
                'skip_curation': self.config.skip_curation,
                'strict_curation': self.config.strict_curation,
                'only_missing': self.config.only_missing,
                'plant_id': self.config.plant_id,
                'start_from': self.config.start_from,
                'end_at': self.config.end_at,
                'outputs': {
                    'images': self.config.images_output,
                    'care': self.config.care_output,
                    'safety': self.config.safety_output,
                    'geography': self.config.geography_output,
                    'floramind': self.config.floramind_output,
                    'aliases': self.config.aliases_output,
                    'final_data': self.config.merge_output_final,
                    'final_aliases': self.config.merge_output_aliases,
                    'final_validation': self.config.merge_output_validation,
                },
            },
            'stages': self.stage_reports,
            'error': error,
        }
        _safe_json(self.config.run_summary_path, payload)
        self.logger.info('Run summary written: %s', self.config.run_summary_path)

    def run(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]] | None:
        self.logger.info('PIPELINE START')
        self.logger.info('Project root: %s', PROJECT_ROOT)
        self.logger.info('Workflow stages: %s -> %s', self.config.start_from, self.config.end_at)
        self.logger.info('Debug log file: %s', self.config.run_log_path)

        error: str | None = None
        try:
            if not self.config.skip_curation:
                self._run_stage(
                    stage='curate',
                    func=curate,
                    kwargs={
                        'input_path': self.config.input_path,
                        'strict': self.config.strict_curation,
                    },
                )
            else:
                self.logger.info('STAGE SKIP [curate]: --skip-curation enabled')

            self._run_stage(
                stage='taxonomy',
                func=run_taxonomy,
                kwargs={
                    'input_path': self.config.taxonomy_input,
                    'only_missing': self.config.only_missing,
                    'plant_id': self.config.plant_id,
                    'verify_only': False,
                },
            )

            self._run_stage(
                stage='images',
                func=run_images,
                kwargs={
                    'taxonomy_input': os.path.join(PROJECT_ROOT, 'taxonomy', 'taxonomy.json'),
                    'plant_list_input': self.config.taxonomy_input,
                    'only_missing': self.config.only_missing,
                    'plant_id': self.config.plant_id,
                    'max_attempts': self.config.image_max_attempts,
                    'min_width': self.config.image_min_width,
                    'min_height': self.config.image_min_height,
                },
            )

            self._run_stage(
                stage='care',
                func=run_care,
                kwargs={
                    'plant_list_input': self.config.taxonomy_input,
                    'taxonomy_input': os.path.join(PROJECT_ROOT, 'taxonomy', 'taxonomy.json'),
                    'output_path': self.config.care_output,
                    'only_missing': self.config.only_missing,
                    'skip_perenual': self.config.skip_perenual,
                    'plant_id': self.config.plant_id,
                    'trefle_token': self.config.trefle_token,
                    'perenual_key': self.config.perenual_key,
                    'verify_only': False,
                    'exit_on_rate_limit': False,
                },
            )

            self._run_stage(
                stage='safety',
                func=run_safety,
                kwargs={
                    'plant_list_input': self.config.taxonomy_input,
                    'taxonomy_input': os.path.join(PROJECT_ROOT, 'taxonomy', 'taxonomy.json'),
                    'lookup_output': self.config.safety_lookup_output,
                    'output_path': self.config.safety_output,
                    'only_missing': self.config.only_missing,
                    'plant_id': self.config.plant_id,
                    'rebuild_lookup': self.config.rebuild_safety_lookup,
                    'test_mode': False,
                    'skip_test_gate': self.config.skip_safety_test_gate,
                    'verify_only': False,
                },
            )

            self._run_stage(
                stage='geography',
                func=run_geography,
                kwargs={
                    'plant_list_input': self.config.taxonomy_input,
                    'taxonomy_input': os.path.join(PROJECT_ROOT, 'taxonomy', 'taxonomy.json'),
                    'care_input': self.config.care_output,
                    'output_path': self.config.geography_output,
                    'only_missing': self.config.only_missing,
                    'plant_id': self.config.plant_id,
                    'verify_only': False,
                    'anthropic_api_key': self.config.anthropic_api_key,
                },
            )

            self._run_stage(
                stage='floramind',
                func=run_floramind,
                kwargs={
                    'plant_list_input': self.config.taxonomy_input,
                    'taxonomy_input': os.path.join(PROJECT_ROOT, 'taxonomy', 'taxonomy.json'),
                    'care_input': self.config.care_output,
                    'output_path': self.config.floramind_output,
                    'validation_output_path': self.config.floramind_validation_output,
                    'only_missing': self.config.only_missing,
                    'plant_id': self.config.plant_id,
                    'verify_only': False,
                    'skip_6c': self.config.skip_6c,
                    'batch_size_6a': self.config.floramind_batch_size_6a,
                    'batch_size_6b_global': self.config.floramind_batch_size_6b_global,
                    'anthropic_api_key': self.config.anthropic_api_key,
                },
            )

            self._run_stage(
                stage='aliases',
                func=run_aliases,
                kwargs={
                    'plant_list_input': self.config.taxonomy_input,
                    'taxonomy_input': os.path.join(PROJECT_ROOT, 'taxonomy', 'taxonomy.json'),
                    'output_path': self.config.aliases_output,
                    'only_missing': self.config.only_missing,
                    'plant_id': self.config.plant_id,
                    'verify_only': False,
                    'skip_claude': self.config.skip_aliases_claude,
                    'anthropic_api_key': self.config.anthropic_api_key,
                },
            )

            merge_result = self._run_stage(
                stage='merge',
                func=run_merge,
                kwargs={
                    'plant_list_input': self.config.taxonomy_input,
                    'taxonomy_input': os.path.join(PROJECT_ROOT, 'taxonomy', 'taxonomy.json'),
                    'images_input': os.path.join(PROJECT_ROOT, 'images', 'image_index.json'),
                    'care_input': self.config.care_output,
                    'safety_input': self.config.safety_output,
                    'geography_input': self.config.geography_output,
                    'floramind_input': self.config.floramind_output,
                    'aliases_input': self.config.aliases_output,
                    'output_final': self.config.merge_output_final,
                    'output_aliases': self.config.merge_output_aliases,
                    'output_validation': self.config.merge_output_validation,
                    'only_missing': self.config.only_missing,
                    'plant_id': self.config.plant_id,
                    'verify_only': False,
                    'strict_inputs': self.config.strict_merge_inputs,
                },
            )

            self.logger.info('PIPELINE COMPLETE')
            self._write_summary(status='success')
            return merge_result
        except Exception as exc:
            error = f'{exc.__class__.__name__}: {exc}'
            self.logger.error('PIPELINE FAILED: %s', error)
            self.logger.error('TRACEBACK:\n%s', traceback.format_exc())
            self._write_summary(status='failed', error=error)
            raise


def run_pipeline(config: PipelineConfig) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]] | None:
    """Programmatic entry-point for the full multi-component workflow."""
    return PipelineOrchestrator(config).run()


def _parse_args() -> PipelineConfig:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--input',
        default=os.path.join(PROJECT_ROOT, 'curated_plant_list.json'),
        help='Starting raw plant-list input for curation',
    )
    parser.add_argument(
        '--skip-curation',
        action='store_true',
        help='Skip plant-list curation and use existing plant_list/plant_list.json',
    )
    parser.add_argument(
        '--strict-curation',
        action='store_true',
        help='Enable strict region distribution check in curation',
    )
    parser.add_argument(
        '--only-missing',
        action='store_true',
        help='Pass resume behavior to all stages that support checkpoints',
    )
    parser.add_argument('--plant-id', help='Run the workflow for a single plant_id')
    parser.add_argument(
        '--start-from',
        choices=STAGES,
        default='curate',
        help='Start execution from this stage',
    )
    parser.add_argument(
        '--end-at',
        choices=STAGES,
        default='merge',
        help='Stop execution after this stage',
    )

    parser.add_argument('--trefle-token', help='Override Trefle token (env fallback if omitted)')
    parser.add_argument('--perenual-key', help='Override Perenual API key (env fallback if omitted)')
    parser.add_argument('--anthropic-api-key', help='Override Anthropic API key (env fallback if omitted)')

    parser.add_argument('--rebuild-safety-lookup', action='store_true', help='Rebuild ASPCA lookup before safety matching')
    parser.add_argument('--skip-safety-test-gate', action='store_true', help='Skip ASPCA known-set gate (debug only)')
    parser.add_argument('--skip-perenual', action='store_true', help='Disable Perenual calls in care stage')
    parser.add_argument('--skip-6c', action='store_true', help='Disable FloraMind pass 6c validation')
    parser.add_argument('--skip-aliases-claude', action='store_true', help='Disable Claude cultivar/trade aliases')
    parser.add_argument('--strict-merge-inputs', action='store_true', help='Fail merge if optional input files are missing/invalid')
    parser.add_argument(
        '--floramind-batch-size-6a',
        type=int,
        default=5,
        help='Plants per Claude request in FloraMind pass 6a (smaller is safer against truncation)',
    )
    parser.add_argument(
        '--floramind-batch-size-6b-global',
        type=int,
        default=10,
        help='Plants per Claude request in FloraMind pass 6b global',
    )

    parser.add_argument('--image-max-attempts', type=int, default=3, help='Max image candidates per plant')
    parser.add_argument('--image-min-width', type=int, default=600, help='Minimum accepted image width')
    parser.add_argument('--image-min-height', type=int, default=600, help='Minimum accepted image height')

    parser.add_argument(
        '--care-output',
        default=os.path.join(PROJECT_ROOT, 'care', 'care_data.json'),
        help='Care stage output path',
    )
    parser.add_argument(
        '--safety-output',
        default=os.path.join(PROJECT_ROOT, 'safety', 'safety.json'),
        help='Safety stage output path',
    )
    parser.add_argument(
        '--safety-lookup-output',
        default=os.path.join(PROJECT_ROOT, 'safety', 'aspca_lookup.json'),
        help='Safety lookup cache output path',
    )
    parser.add_argument(
        '--geography-output',
        default=os.path.join(PROJECT_ROOT, 'geography', 'geography.json'),
        help='Geography stage output path',
    )
    parser.add_argument(
        '--floramind-output',
        default=os.path.join(PROJECT_ROOT, 'floramind', 'floramind_fields.json'),
        help='FloraMind stage output path',
    )
    parser.add_argument(
        '--floramind-validation-output',
        default=os.path.join(PROJECT_ROOT, 'floramind', 'validation_report.json'),
        help='FloraMind stage validation output path',
    )
    parser.add_argument(
        '--aliases-output',
        default=os.path.join(PROJECT_ROOT, 'aliases', 'aliases.json'),
        help='Aliases stage output path',
    )
    parser.add_argument(
        '--final-output',
        default=os.path.join(PROJECT_ROOT, 'final_data.json'),
        help='Final merged plant output path',
    )
    parser.add_argument(
        '--final-aliases-output',
        default=os.path.join(PROJECT_ROOT, 'final_aliases.json'),
        help='Final flattened aliases output path',
    )
    parser.add_argument(
        '--final-validation-output',
        default=os.path.join(PROJECT_ROOT, 'final_validation_report.json'),
        help='Final merge validation report path',
    )
    parser.add_argument(
        '--run-log',
        default=os.path.join(PROJECT_ROOT, 'pipeline_run.log'),
        help='Workflow debug log file path',
    )
    parser.add_argument(
        '--run-summary',
        default=os.path.join(PROJECT_ROOT, 'pipeline_run_summary.json'),
        help='Workflow run summary JSON path',
    )

    args = parser.parse_args()

    if STAGES.index(args.start_from) > STAGES.index(args.end_at):
        raise SystemExit('--start-from must be earlier than or equal to --end-at')

    load_dotenv(os.path.join(PROJECT_ROOT, '.env'))
    load_dotenv()

    trefle_token = args.trefle_token or os.getenv('TREFLE_API_KEY') or os.getenv('TREFLE_TOKEN')
    perenual_key = args.perenual_key or os.getenv('PERENUAL_API_KEY')
    anthropic_api_key = args.anthropic_api_key or os.getenv('ANTHROPIC_API_KEY')

    return PipelineConfig(
        input_path=args.input,
        skip_curation=args.skip_curation,
        strict_curation=args.strict_curation,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
        start_from=args.start_from,
        end_at=args.end_at,
        care_output=args.care_output,
        safety_lookup_output=args.safety_lookup_output,
        safety_output=args.safety_output,
        geography_output=args.geography_output,
        floramind_output=args.floramind_output,
        floramind_validation_output=args.floramind_validation_output,
        aliases_output=args.aliases_output,
        merge_output_final=args.final_output,
        merge_output_aliases=args.final_aliases_output,
        merge_output_validation=args.final_validation_output,
        trefle_token=trefle_token,
        perenual_key=perenual_key,
        anthropic_api_key=anthropic_api_key,
        rebuild_safety_lookup=args.rebuild_safety_lookup,
        skip_safety_test_gate=args.skip_safety_test_gate,
        skip_perenual=args.skip_perenual,
        skip_6c=args.skip_6c,
        skip_aliases_claude=args.skip_aliases_claude,
        strict_merge_inputs=args.strict_merge_inputs,
        image_max_attempts=max(1, args.image_max_attempts),
        image_min_width=max(1, args.image_min_width),
        image_min_height=max(1, args.image_min_height),
        floramind_batch_size_6a=max(1, args.floramind_batch_size_6a),
        floramind_batch_size_6b_global=max(1, args.floramind_batch_size_6b_global),
        run_log_path=args.run_log,
        run_summary_path=args.run_summary,
    )


def main() -> None:
    config = _parse_args()
    run_pipeline(config)


if __name__ == '__main__':
    main()
