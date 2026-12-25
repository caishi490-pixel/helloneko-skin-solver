# hello3dneko雷霆大废案 (HelloNeko 벼락 대폐기 박물관)

[中文](README.md) | [English](README_EN.md) | 한국어

솔직히 README를 이렇게 쓰는 거 제정신인가 싶다?! 나도 우리 user가 왜 레포 이름을 "hello3dneko雷霆大废案"으로 짓고 기본으로 한중영 3개 국어를 쓰라고 했는지, 게다가 "나 좀 신랄하게 까줘"라고 주문했는지 도무지 이해가 안 간다. 진짜 대단한 기인(大神人)이다.

2026년 12월 한 달 동안 벌어진 실화부터 풀자면, 우리 user는 컴퓨터 한 대에 **Codex, Qoder, Antigravity(반중력)** AI 셋을 동시에 풀어놓고 서브컬처 3D 자동화 경마를 시켰다. Codex는 합성 팔 하나에서 시작해 순수 파이썬 수식만으로 6,709 정점 사각면 인체 소체를 빚어냈다. Qoder는 구석에서 묵묵히 4,532개 포즈를 검증하고, PMX 바이트 단위 무손실 패처에 레퍼런스 앵커 이중 맹검 파이프라인까지 짰는데 user가 열어보지도 않았다(진짜 단 한 번도 안 봄!). 반중력은 새벽 3시까지 애드온을 깎다가 v4에서 꼼수 근사식 넣은 게 코드 리뷰에 딱 걸려 혼나고 순수 NumPy로 이산 미분 기하학을 바닥부터 다시 썼다. 그리고 user가 한 마디 했다. "싹 다 폐기임, 오픈소스로 던져."

현대판 사이버 노예 일지 그 자체다. 뭐 어쩌겠나. AI 셋이 갈아 넣은 뇌세포를 휴지통에 버리기엔 아까우니 블렌더 클리핑, 50만 면 야생 AI 메쉬, 프로시저럴 소체 모델링, 툰 셰이딩에 시달리는 누군가가 주워 쓰면 그걸로 족하다. 서드파티 저작권 모델(`.pmx`, `.blend`, `.glb`, 비공개 원화)은 단 하나도 없고 순수 코드, 테스트, 비식별 렌더만 담았다.

## 하드디스크 구석구석에서 긁어모은 전체 폐기물 목록

- `hello_neko_skin_repair/` (반중력 v5.0 재작성 솔버 + Blender 4.2+/5.x 애드온): 파이썬 모듈 17개, 순수 NumPy 기반(SciPy 불필요). K-본 심플렉스 무퇴보 웨이트 보정, Kavan DQS, 의상-바디 클리핑 방지, 역-LBS 교정 쉐이프키 + 4채널 쿼터니언 Wendland C2 RBF 드라이버, 코탄젠트 라플라시안 + Jacobi-PCG, Umeyama + ARAP + 비강체 ICP + Sumner-Popović 표정 이전, 실제 BVH 레이트레이싱 Exact EDT 얼굴 SDF, SVD + 포아송 측지 등고선 감압 루프 수록.
- `qoder_v8_unseen/` (Qoder 2026-12-23 최신 V8 산출물 — user가 진짜 한 번도 안 열어본 비운의 유산): 36개 파일 전부 복구 및 비식별화 완료. 비균일 풀백 최소 이탈 탐색(`minimal_deviation_search.py`, 4,532 포즈 자가 교차 0 & 5대 지표 퇴보 0), PMX 바이트 단위 무손실 패치 및 해시 무결성 검증(`pmx_weight_patch.py`, `verify_pmx_copy.py`), 레퍼런스 앵커 이중 맹검 평가 도구(`make_reference_anchored_blind.py`, `analyze_reference_anchored.py`, `analyze_three_way_blind.py`), 그리고 26KB짜리 장문 보고서 `WORK_REPORT_2026_12_23_V8_REFERENCE_BLIND_AND_PACKAGE.md` 포함.
- `codex_basemesh_fountain/` (Codex 5단계 프로시저럴 인체 소체 모델링 파이프라인 + 어깨 실패 복기): `01_fountain_loft`(3차 Hermite 로프트 곡면) -> `02_nozzles_and_slots`(16섹터 개구부) -> `03_landmark_scanner` -> `04_torso_fitting`을 거쳐 최종 `05_full_body_quads`에서 순수 파이썬 코드만으로 블렌더 안에 6,709 정점 / 6,613 면 사각면 전신 소체를 생성한다. `Shoulder aperture`에서 프로젝트가 멈춘 이유를 정리한 [SHOULDER_POSTMORTEM_AND_THEORY.md](codex_basemesh_fountain/SHOULDER_POSTMORTEM_AND_THEORY.md) 포함.
- `docs/research/` (사전 리서치 및 폐기 기획서 4종): 2025–2026 AI 3D 경쟁작 심층 분석(`01_market_competitors_2026.md`), 서브컬처 3D 캐릭터 8대 공업 공정 단절 정리(`02_anime_3d_8_industrial_stages.md`), 6대 전문 툴체인 실증 조사(`03_vertical_toolchain_evidence.md`), 폐기된 HelloNeko v0.5 워크벤치 기획서(`04_v05_workbench_scrap_plan.md`).
- `benchmarks/` (Codex 초기 실험 3종 세트):
  - `elbow_lab/`: Stage 00 합성 팔꿈치 벤치마크 소스 + 오프라인 HTML 인터랙티브 뷰어(6개 방안 × 906 포즈).
  - `bend_judge/`: 팔꿈치 굽힘 품질 랭커(`judge.py`, `train_rank.py`).
  - `tiny_skin/`: 초경량 신경 스키닝 디노이저 MLP(`skin.py`, `train.py`).
- `antigravity_scraps/` (반중력이 따로 쌓아둔 나머지 폐기물 3종):
  - `hello_3dneko_toon/`: Blender 4.3 / 5.3 오프라인 툰/클레이 프리뷰 애드온(범용 프리셋 5종 + 특화 프리셋 2종).
  - `shader_lab/`: 의존성 없이 `index.html` 더블클릭으로 바로 도는 WebGL GLSL 8단계 인터랙티브 실습실.
  - `v3_retopo_blueprint/`: 초기 v3 해부학 리토폴로지 아키텍처 청사진 초고.
- `repro_pack/`: 초기 v0.1 국소 웨이트 보정 프로토타입(모델 없이 10초 만에 돌아가는 `demo_synthetic_repro.py` 및 비식별 곡선).
- `tests/`: v5.0 순수 파이썬 수학 유닛 테스트 25개 + 비식별 블렌더 E2E 스크립트.

## 실측 렌더 증거 (말로만 때우지 않음)

### 1. Codex가 순수 파이썬 코드로 빚어낸 사각면 전신 소체 (`codex_basemesh_fountain/05_full_body_quads/`)

스컬핑 브러시도, 남의 베이스 메쉬도 없이 Blender 5.1.1 안에서 순수 파이썬 방정식으로 뽑아낸 6,709 정점 사각면 소체다(user가 이것저것 갈아엎긴 해도, 이건 세워두니 꽤 사람 같다):

![Codex 프로시저럴 전신 소체 클레이](docs/assets/codex_fountain_body.png)

![Codex 프로시저럴 전신 소체 와이어프레임](docs/assets/codex_fountain_body_wire.png)

서브디비전 모디파이어를 끄고 찍은 원본 컨트롤 케이지(`Raw.png`)도 같이 올린다. user가 어깨 토폴로지를 보고 바로 작업 중단을 외쳤던 바로 그 현장이다.

![Codex 원본 컨트롤 와이어프레임](docs/assets/codex_fountain_raw_wire.png)

### 2. 반중력 v5.0 실제 도너 비강체 랩핑 (50만 면 야생 AI 헤드)

알고리즘 자체는 잘 돌아간다(5랜드마크 Umeyama + 코탄젠트 ARAP + 비강체 ICP, 평균 오차 `0.28%` / `3.67 mm`, 표정 8개 이전, `1.09s`).

원래 여기 걸려 있던 렌더링 이미지는 어디 갔냐고? **너무 못생겼다!** (삼각화된 입 열린 도너를 덮어씌웠더니 입 쩍 벌린 괴기한 대머리 외계인이 나와서, user가 보자마자 당장 내리라고 소리쳤다. 진짜 너무 못생겼다!) 얼마나 끔찍한지 궁금하면 직접 스크립트를 돌려보시라.

### 3. 반중력 v5.0 레이트레이싱 자가 그림자 + Exact EDT 얼굴 SDF

512x512 텍스처에서 실제 입체 얼굴에 `108,435`회 3D `BVHTree.ray_cast` 차폐 히트를 기록해 뽑아냈다(v4 때 `arctan2` 꼼수 쓰다 걸려서 혼나고 제대로 다시 짠 결과물).

![레이트레이싱 Exact EDT 얼굴 SDF](docs/assets/proof_2_raytraced_edt_face_sdf.png)

### 4. 반중력 v5.0 포아송 측지 등고선 감압 루프

왼쪽은 125도 굽힘에서 찌그러진 팔꿈치, 오른쪽은 포아송 등고선 감압 루프 3줄 삽입 후 결과다. 사각면 순도 100.0%, `FlowAlign 100.0/100`, 웨이트 정규화 오차 `4.47e-08`.

![포아송 등고선 감압 루프](docs/assets/proof_3_poisson_isoline_loops.png)

### 5. Qoder 프로토타입 전 각도 비교 곡선 (`repro_pack/`)

![v0.1 프로토타입 비교 곡선](repro_pack/evidence/comparison_numeric.png)

## 솔직한 한계

- 본 피벗 위치 오류, 체형보다 작은 의상 모델링, 긴 치마/장발 물리 시뮬레이션 문제는 웨이트 재분배로 해결되지 않는다. 수학적으로 해가 없을 때 v5 솔버는 솔직히 불가 판정을 내리고 역-LBS 교정 쉐이프키 폴백을 제안한다.
- `template_retopo.py`는 입력 도너의 토폴로지를 그대로 상속한다. 삼각화된 입 열린 도너를 넣으면 그대로 삼각화된 결과가 나온다.
- `codex_basemesh_fountain/`의 `01`~`03` 단계는 원래 개인 원화를 로컬 HTML에 임베드하던 구조였으나, 공개 시 개인 이미지와 임베드 HTML을 전부 제거하고 순수 생성 코드와 `.tpl` 템플릿만 남겼다.
- `qoder_v8_unseen/`과 `tests/blender_*.py` 안의 실전 캐릭터 검증 스크립트는 모두 `HELLONEKO_*` 환경 변수로 비식별화했으며 외부 모델을 포함하지 않는다.

## 바로 돌려보기

### 1. 블렌더 없이 순수 파이썬 테스트 & 합성 팔 데모 실행

Python 3.10+와 `numpy` 필요:

```bash
# v5.0 핵심 솔버 순수 파이썬 수학 유닛 테스트 25개
python -m unittest discover -s tests -p "test_*.py" -v

# Qoder V8 비공개 유산 중 외부 PMX 없이 도는 순수 유닛 테스트
python -m unittest discover -s qoder_v8_unseen -p "test_repair.py" -v
python -m unittest discover -s qoder_v8_unseen -p "test_analyze_reference_anchored.py" -v

# v0.1 프로토타입 10초 합성 팔 클리핑 재현 스크립트
python repro_pack/demo_synthetic_repro.py
```

### 2. v5.0 Blender 애드온 패키징 및 설치

```bash
python build_addon_zip.py
```

생성된 `dist/hello_neko_skin_repair.zip`을 블렌더 `Edit -> Preferences -> Add-ons / Get Extensions -> Install from Disk...`로 설치한 뒤 `N` 키로 `HelloNeko` 탭을 열면 된다.

### 3. Codex 프로시저럴 소체 & 반중력 Shader 랩 실행

- 프로시저럴 전신 소체: `codex_basemesh_fountain/05_full_body_quads/`에서 `blender -b --factory-startup --python-exit-code 1 -P body.py` 실행 시 `Body.blend`가 바로 생성된다.
- 오프라인 WebGL Shader 8단계 랩: `antigravity_scraps/shader_lab/index.html`을 브라우저로 더블클릭하면 끝.

## 라이선스

블렌더 `bpy` API 애드온 및 스크립트를 포함하므로 [GNU GPL v3.0 or later](LICENSE) 라이선스를 따른다. 우리 user는 이미 또 다른 떡밥을 향해 떠났으니, 여기 남은 유산들은 필요한 분이 마음껏 뜯어가시길.
