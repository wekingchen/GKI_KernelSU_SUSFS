#!/usr/bin/env python3
"""Read-only, provenance-bound stage snapshot. Workflow success is never a stage."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

_spec408 = importlib.util.spec_from_file_location('ota408_proof', Path(__file__).with_name('ota408_promotion_proof.py'))
_proof408 = importlib.util.module_from_spec(_spec408)
_spec408.loader.exec_module(_proof408)

REPO = 'wekingchen/GKI_KernelSU_SUSFS'
CANDIDATE = 'xiaomi-sm8850-os4-ota-auto-candidate.yml'
STAGES = ('NO_NEW_OTA', 'GKI_BUILT', 'ABI_BLOCKED', 'TESTBOOT_READY', 'WAITING_HUMAN',
          'BASELINE_VERIFIED', 'CUSTOM_UNVERIFIED', 'LKG_ARCHIVED')

def require(ok, message):
    if not ok:
        raise ValueError(message)

def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', f'repos/{REPO}/{path}']))

def env(path):
    return dict(l.split('=', 1) for l in Path(path).read_text().splitlines() if '=' in l and not l.startswith('#'))

def file_sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def asset_sha(asset):
    value = asset.get('digest', '')
    require(bool(re.fullmatch('sha256:[a-f0-9]{64}', value)), 'GitHub asset digest unavailable; cannot validate stage')
    return value[7:]

def get_asset(release, name):
    matches = [a for a in release['assets'] if a['name'] == name]
    require(len(matches) == 1, 'missing/duplicate release asset: ' + name)
    return matches[0]

def download_asset(asset, path):
    with Path(path).open('wb') as out:
        subprocess.run(['gh', 'api', '-H', 'Accept: application/octet-stream',
                        f'repos/{REPO}/releases/assets/{asset["id"]}'], stdout=out, check=True)
    require(file_sha(path) == asset_sha(asset), 'release asset digest mismatch')

def artifact(run, name, root):
    matches = [a for a in api(f'actions/runs/{run}/artifacts?per_page=100')['artifacts']
               if a['name'] == name and not a['expired']]
    if not matches:
        return None
    require(len(matches) == 1, 'ambiguous run artifact')
    folder = Path(root) / f'{run}-{matches[0]["id"]}'
    folder.mkdir()
    subprocess.run(['gh', 'run', 'download', str(run), '--repo', REPO, '--name', name,
                    '--dir', str(folder)], check=True)
    return folder

def diagnostic_task_matches(path, run, build, stock_sha):
    """Expose phone follow-up only for the exact verified read-only BLOCKED task."""
    if not path.is_file():
        return False
    try:
        task = json.loads(path.read_text(encoding='utf-8'))
        return (task.get('schema') == 'pandora-ota-diagnostic-task-v1'
                and task.get('device') == 'pandora'
                and task.get('repository') == REPO
                and task.get('status') == 'ABI_BLOCKED_DIAGNOSABLE'
                and task.get('source_run_id') == run['id']
                and task.get('source_head_sha') == run['head_sha']
                and task.get('stock_build') == build
                and task.get('stock_input_sha256') == stock_sha
                and isinstance(task.get('candidate_commit'), str)
                and bool(re.fullmatch('[a-f0-9]{40}', task['candidate_commit']))
                and task.get('commands') == []
                and task.get('device_write_allowed') is False
                and task.get('safe_to_flash') is False
                and task.get('promote_lkg') is False
                and task.get('requires_manual_review') is True
                and task.get('upload_requires_confirmation') is True
                and isinstance(task.get('issues'), list) and bool(task['issues'])
                and isinstance(task.get('checks'), list) and bool(task['checks']))
    except (OSError, ValueError, TypeError):
        return False


def valid_run(run, workflow):
    return (run.get('head_branch') == 'dev' and run.get('status') == 'completed'
            and run.get('path') == '.github/workflows/' + workflow
            and run.get('event') in ('workflow_dispatch', 'schedule', 'release', 'workflow_run')
            and bool(re.fullmatch('[a-f0-9]{40}', run.get('head_sha', ''))))

def binding(report, source, pinned_legacy_boot=None):
    legacy = (pinned_legacy_boot is not None and report.get('status') == 'SAME_PINNED_BUILD'
              and report.get('source_provenance') == 'LEGACY_PINNED_BOOT_SHA256_ONLY'
              and report.get('stock_boot_sha256') == pinned_legacy_boot
              and bool(re.fullmatch('[a-f0-9]{64}', pinned_legacy_boot)))
    require(report.get('device') == 'pandora' and (report.get('kernel_marker_verified') is True or legacy),
            'unverified stock identity')
    require(str(report.get('github_asset_id')) == str(source['id'])
            and report.get('ota_source_id') == asset_sha(source), 'stock input changed')
    require(bool(re.fullmatch(r'OS[0-9]+\.[0-9.]+[A-Z0-9]+', report.get('build', ''))), 'invalid build')

def baseline_matches(rec, stock, image, symvers):
    return (rec.get('status') == 'HUMAN_ATTESTED_BASELINE_BOOTED'
            and rec.get('device') == 'pandora' and rec.get('stock_build') == stock['build']
            and rec.get('stock_input_sha256') == stock['ota_source_id']
            and str(rec.get('stock_release_asset_id')) == str(stock['github_asset_id'])
            and rec.get('candidate_image_sha256') == image
            and rec.get('module_symvers_sha256') == symvers
            and rec.get('observed_boot_completed') == '1'
            and rec.get('modules_basic_check') == 'PASS_HUMAN_ATTESTED')

def trusted_lkg_source(run, stable):
    """Ordinary custom builds remain manual; only the exact promoted #43 push is an exception."""
    if (run.get('id') != stable.get('source_run_id') or
            run.get('head_sha') != stable.get('source_head_sha') or
            run.get('conclusion') != 'success'):
        return False
    if run.get('event') == 'workflow_dispatch':
        return valid_run(run, 'xiaomi-sm8850-os4-custom.yml')
    return (_proof408.exact_source(run)
            and stable.get('generation') == 8
            and stable.get('archive_tag') == 'pandora-os4-lkg-gen8'
            and stable.get('stock_build') == _proof408.BUILD
            and stable.get('stock_input_sha256') == _proof408.STOCK
            and stable.get('stock_release_asset_id') == 804619319
            and stable.get('image_sha256') == _proof408.IMAGE
            and stable.get('boot_sha256') == _proof408.BOOT
            and stable.get('anykernel_sha256') == _proof408.PACKAGE_SHA
            and stable.get('reproduction', {}).get('symvers_sha256') == _proof408.SYMVERS)


def versioned_lkg_snapshot(result, build, source, source_digest, root):
    """Render an already-published, exact same-stock LKG before old static ABI history.

    This only changes the read-only *stage display*. It must never modify the
    OEM checker, mark the original static ABI PASS, or authorize a new OTA.
    """
    pointer = Path('.github/config/ota-lkg-current.json')
    if not pointer.is_file():
        return False
    stable = json.loads(pointer.read_text(encoding='utf-8'))
    if (stable.get('stock_build') != build or
            stable.get('stock_input_sha256') != source_digest or
            stable.get('stock_release_asset_id') != source['id']):
        # An LKG for a previous OTA must not shadow the current input's ABI gate.
        return False
    generation = stable.get('generation')
    require(stable.get('schema') == 1 and stable.get('device') == 'pandora' and
            stable.get('status') == 'USER_PROMOTED_OTA_LKG' and
            stable.get('attestation') ==
            'USER_CONFIRMED_BOOT_AND_PERSISTENT_STABILITY_NOT_REMOTE_HARDWARE_PROOF' and
            type(generation) is int and generation >= 5 and
            stable.get('archive_tag') == f'pandora-os4-lkg-gen{generation}' and
            stable.get('reproduction', {}).get('rebuild_verification') ==
            'NORMALIZED_IMAGE_AND_EXACT_SYMVERS_CONFIG_PASS',
            'current same-OTA LKG pointer lacks verified provenance')
    run_id = stable.get('source_run_id')
    head = stable.get('source_head_sha', '')
    require(type(run_id) is int and run_id > 0 and
            bool(re.fullmatch('[a-f0-9]{40}', head)),
            'current LKG source run is invalid')
    run = api(f'actions/runs/{run_id}')
    require(trusted_lkg_source(run, stable),
            'current LKG source run is not a trusted successful custom build')
    tag = stable['archive_tag']
    release = api('releases/tags/' + tag)
    require(release.get('tag_name') == tag and release.get('draft') is False and
            release.get('prerelease') is False,
            'current LKG release is not a published stable version')
    # Gen6+ archives carry the exact user-attested boot and AnyKernel3. The
    # rebuilt CI-only files cannot satisfy these names or SHA requirements.
    for suffix, sha_key in (
            ('ORIGINAL-USER-ATTESTED-boot.img', 'boot_sha256'),
            ('ORIGINAL-USER-ATTESTED-AnyKernel3.zip', 'anykernel_sha256')):
        name = f'{build}-Gen{generation}-{suffix}'
        asset = get_asset(release, name)
        require(asset_sha(asset) == stable.get(sha_key),
                'LKG user-tested asset digest does not match current pointer')
        result['release_assets'].append(dict(
            tag=tag, id=asset['id'], name=asset['name'], sha256=asset_sha(asset)))
    # Bind a third independently archived asset to the exact pointer bytes.
    record = get_asset(release, 'ota-lkg-promotion-record.json')
    require(asset_sha(record) == file_sha(pointer),
            'archived LKG promotion record differs from the dev pointer')
    downloaded = Path(root) / 'stage-lkg-promotion-record.json'
    download_asset(record, downloaded)
    require(downloaded.read_bytes() == pointer.read_bytes(),
            'downloaded LKG promotion record differs from dev pointer')
    result['release_assets'].append(dict(
        tag=tag, id=record['id'], name=record['name'], sha256=asset_sha(record)))
    result.update(stage='LKG_ARCHIVED',
                  source_run_id=run_id, source_head_sha=head,
                  milestones=['GKI_BUILT', 'LKG_ARCHIVED'],
                  detail=(f'{build} 同版本用户确认的 Gen {generation} 已正式归档；'
                          '历史原厂静态 OEM ABI 阻断不等于对已验证同版 LKG 的撤销，'
                          '也不能用此 LKG 放行下一次 OTA。'))
    return True


def collect(root):
    require(os.environ['GITHUB_REPOSITORY'] == REPO and os.environ['GITHUB_REF_NAME'] == 'dev', 'trusted dev only')
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    require(head == os.environ['GITHUB_SHA'], 'checkout differs from producer run')
    fixed = api('releases/tags/pandora-os4-stock-input')
    inputs = [a for a in fixed['assets'] if a['name'].endswith('xm.zip')]
    require(not fixed['draft'] and len(inputs) == 1, 'fixed input transaction unresolved')
    source = inputs[0]
    source_digest = asset_sha(source)
    runs = api(f'actions/workflows/{CANDIDATE}/runs?branch=dev&per_page=30')['workflow_runs']
    report, origin = None, None
    # Audit report, not the overall conclusion, binds the current input/build.
    for run in runs:
        if not valid_run(run, CANDIDATE):
            continue
        folder = artifact(run['id'], f'pandora-ota-input-audit-{run["id"]}', root)
        if not folder or not (folder / 'stock-report.json').is_file():
            continue
        trial = json.loads((folder / 'stock-report.json').read_text())
        if str(trial.get('github_asset_id')) == str(source['id']) and trial.get('ota_source_id') == source_digest:
            pinned = None
            if trial.get('source_provenance') == 'LEGACY_PINNED_BOOT_SHA256_ONLY':
                config = env('.github/config/pandora-os4-stock-input.env')
                require(trial.get('build') == config.get('OS4_STOCK_INPUT_BUILD'), 'legacy build differs from pin')
                pinned = config.get('OS4_STOCK_BOOT_SHA256')
            binding(trial, source, pinned)
            report, origin = trial, run
            break
    require(report is not None, 'no retained input audit for current asset; run candidate inspection/recovery first')
    build = report['build']
    result = dict(schema='pandora-os4-stage-v1', repository=REPO, device='pandora',
                  producer_run_id=int(os.environ['GITHUB_RUN_ID']), producer_head_sha=head,
                  build=build, stock_asset_id=source['id'], stock_input_sha256=source_digest,
                  source_run_id=origin['id'], source_head_sha=origin['head_sha'],
                  stage='NO_NEW_OTA', milestones=[], release_assets=[],
                  safe_to_flash=False, diagnostic_task_available=False, detail='', baseline_record_sha256='', tested_boot_sha256='')
    # A published, exact same-input GenN LKG supersedes a historical raw
    # OEM ABI_BLOCKED for *status display only*; never changes the OEM gate.
    if versioned_lkg_snapshot(result, build, source, source_digest, root):
        return result
    # The current legacy LKG is described independently of an OTA NOOP run.
    lkg = env('.github/config/pandora-os4-full-parity-lkg.env')
    if (build == lkg['LKG_SYSTEM_BUILD'] and report.get('stock_boot_sha256') == lkg['LKG_STOCK_BOOT_SHA256']):
        tag = 'pandora-os4-lkg-gen' + lkg['LKG_PROMOTION_GENERATION']
        release = api('releases/tags/' + tag)
        require(not release['draft'] and not release['prerelease'], 'LKG archive not published')
        for key in ('LKG_FASTBOOT_BOOT_SHA256', 'LKG_PACKAGE_SHA256'):
            matches = [a for a in release['assets'] if a.get('digest') == 'sha256:' + lkg[key]]
            require(len(matches) == 1, 'LKG archive SHA differs from locked configuration')
            a = matches[0]
            result['release_assets'].append(dict(tag=tag, id=a['id'], name=a['name'], sha256=asset_sha(a)))
        a = get_asset(release, f'Xiaomi17Pro-pandora-OS4-Gen{lkg["LKG_PROMOTION_GENERATION"]}-locked-lkg.env')
        require(asset_sha(a) == file_sha('.github/config/pandora-os4-full-parity-lkg.env'), 'LKG locked snapshot differs')
        result['release_assets'].append(dict(tag=tag, id=a['id'], name=a['name'], sha256=asset_sha(a)))
        result.update(stage='LKG_ARCHIVED', source_run_id=int(lkg['LKG_SOURCE_RUN_ID']),
                      source_head_sha=lkg['LKG_SOURCE_RUN_HEAD'], detail='同版本已有人确认稳定并长期归档；本次 OTA 检测可能仅为 NOOP。')
        return result
    if report.get('status') == 'SAME_PINNED_BUILD':
        result['detail'] = '未发现新的 OTA；没有生成新的待测包。'
        return result
    require(report.get('status') == 'NEW_OTA_CANDIDATE', 'input audit blocked')
    tag = 'pandora-os4-ota-candidate-' + build
    release = api('releases/tags/' + tag)
    require(not release['draft'] and release['prerelease'], 'candidate is not permanently archived')
    for name in ('stock-report.json', 'build-metadata.txt', 'gki-candidate.json'):
        download_asset(get_asset(release, name), Path(root) / name)
    archived = json.loads((Path(root) / 'stock-report.json').read_text())
    binding(archived, source)
    require(archived['build'] == build, 'candidate build mismatch')
    meta = env(Path(root) / 'build-metadata.txt')
    require(meta.get('STOCK_INPUT_SHA256') == source_digest and meta.get('STOCK_BUILD') == build
            and meta.get('FLASHABLE') == 'NO', 'candidate provenance mismatch')
    for name, key in (('Image', 'IMAGE_SHA256'), ('Module.symvers', 'SYMVERS_SHA256')):
        a = get_asset(release, name)
        require(asset_sha(a) == meta.get(key), 'candidate SHA mismatch')
        result['release_assets'].append(dict(tag=tag, id=a['id'], name=name, sha256=asset_sha(a)))
    result.update(stage='GKI_BUILT', milestones=['GKI_BUILT'], detail='GKI 已永久归档；待测附件缺失或过期时需显式恢复。')
    # Search retained runs of exactly this input; never infer readiness from a NOOP success.
    for run in runs:
        if not valid_run(run, CANDIDATE) or run.get('conclusion') != 'success':
            continue
        mobile = artifact(run['id'], f'pandora-OTA-MOBILE-FEEDBACK-{build}-{run["id"]}', root)
        if not mobile:
            blocked = artifact(run['id'], f'pandora-OTA-OEM-ABI-TESTBOOT-{build}-{run["id"]}', root)
            if blocked and (blocked / 'ota-abi-report.json').is_file():
                abi = json.loads((blocked / 'ota-abi-report.json').read_text())
                if abi.get('stock_input_sha256') == source_digest and abi.get('stock_build') == build and abi.get('eligible_for_fastboot_boot') is False:
                    available = diagnostic_task_matches(
                        blocked / 'ota-v2-diagnostic-task.json', run, build, source_digest)
                    result.update(stage='ABI_BLOCKED', diagnostic_task_available=available,
                                  detail=(str(abi.get('reason', 'OEM ABI 未通过'))[:450] +
                                          ('' if available else
                                           '；尚无可信的手机补采任务，请先核查来源 ABI 工作流')),
                                  source_run_id=run['id'], source_head_sha=run['head_sha'])
                    break
            continue
        j = json.loads((mobile / 'mobile-test-feedback.json').read_text())
        require(j.get('schema') == 'pandora-mobile-feedback-v1' and j.get('source_run_id') == run['id']
                and j.get('source_head_sha') == run['head_sha'] and j.get('repository') == REPO
                and j.get('build') == build and j.get('eligible_for_fastboot_boot') is True
                and bool(re.fullmatch('[a-f0-9]{64}', j.get('tested_boot_sha256', ''))), 'invalid mobile provenance')
        # The feedback workflow independently requires both exact unexpired artifacts too.
        arts = api(f'actions/runs/{run["id"]}/artifacts?per_page=100')['artifacts']
        for prefix in ('pandora-OTA-UNVERIFIED-GKI-', 'pandora-OTA-OEM-ABI-TESTBOOT-'):
            require(sum(not a['expired'] and a['name'] == f'{prefix}{build}-{run["id"]}' for a in arts) == 1,
                    'test candidate expired; recover it first')
        result.update(stage='WAITING_HUMAN', milestones=['GKI_BUILT', 'TESTBOOT_READY', 'WAITING_HUMAN'],
                      source_run_id=run['id'], source_head_sha=run['head_sha'],
                      tested_boot_sha256=j['tested_boot_sha256'], detail='静态门禁通过，等待电脑临时启动与手机人工测试。')
        break
    record_path = Path(f'.github/config/ota-verified/{build}/verification.json')
    if record_path.is_file():
        rec = json.loads(record_path.read_text())
        require(baseline_matches(rec, report, meta['IMAGE_SHA256'], meta['SYMVERS_SHA256']), 'baseline record differs from current input')
        result.update(stage='BASELINE_VERIFIED', source_run_id=rec['source_ota_run_id'],
                      source_head_sha=rec['source_ota_head_sha'], baseline_record_sha256=file_sha(record_path),
                      detail='同版本开发基线已由人工反馈确认；自定义内核仍需另行测试。')
        result['milestones'].append('BASELINE_VERIFIED')
        custom_runs = api('actions/workflows/xiaomi-sm8850-os4-custom.yml/runs?branch=dev&status=success&per_page=10')['workflow_runs']
        for run in custom_runs:
            if not valid_run(run, 'xiaomi-sm8850-os4-custom.yml'):
                continue
            custom = artifact(run['id'], f'pandora-OTA-CUSTOM-{build}-run-{run["id"]}', root)
            if not custom:
                continue
            # Reuse the existing bytes/fixture/provenance verifier.
            subprocess.run(['python3', 'scripts/xiaomi-os4/cross-ota-lkg.py', 'verify', '--artifact-dir', str(custom),
                            '--run-id', str(run['id']), '--head-sha', run['head_sha']], check=True)
            bound = json.loads((custom / 'verified-baseline.json').read_text())
            require(bound == rec, 'custom kernel uses a different baseline')
            result.update(stage='CUSTOM_UNVERIFIED', custom_run_id=run['id'], custom_head_sha=run['head_sha'],
                          detail='自定义 IMG/实验性 AnyKernel3 已生成，尚未确认为稳定 LKG。')
            result['milestones'].append('CUSTOM_UNVERIFIED')
            break
    return result

def main():
    p = argparse.ArgumentParser(); p.add_argument('--output', type=Path, required=True); a = p.parse_args()
    with tempfile.TemporaryDirectory() as root:
        result = collect(root)
    require(result['stage'] in STAGES, 'unknown stage')
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
