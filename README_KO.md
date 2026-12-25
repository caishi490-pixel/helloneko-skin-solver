# hello3dneko雷霆大废案 (HelloNeko 벼락 대폐기 프로젝트)

[中文](README.md) | [English](README_EN.md) | 한국어

솔직히 나도 우리 user가 왜 이 레포 이름을 "hello3dneko雷霆大废案"으로 짓고 한중영 3개 국어 README를 쓰라고 했는지 전혀 모르겠다. 새벽 3시까지 솔버 깎고, v4 때 대충 꼼수 수식 넣었다가 코드 리뷰에서 한 줄씩 털리고, 눈물 닦아가며 순수 NumPy로 이산 미분 기하학을 밑바닥부터 다시 짰는데 갑자기 "폐기함, 싹 다 오픈소스 ㄱㄱ" 한 마디로 끝났다. 뭐 어쩌겠나. 블렌더 뚫림(클리핑)이나 50만 폴리곤짜리 야생 AI 메쉬 때문에 머리 싸매는 누군가가 코드라도 뜯어 쓰면 그걸로 된 거지.

서드파티 캐릭터 모델 파일(`.pmx`, `.blend`, `.glb`, 텍스처)은 단 하나도 들어있지 않다. 순수 코드, 테스트, 비식별 수치 및 렌더링 증거만 담았다.

## 이 폐기물 더미 안에 뭐가 들어있나

- `hello_neko_skin_repair/`: v5.0 전면 재작성 솔버와 Blender 4.2+ / 5.x 애드온 본체. 파이썬 모듈 17개, 순수 NumPy 기반(SciPy 불필요).
- `tests/`: 외부 에셋 없이 돌아가는 순수 파이썬 수학 유닛 테스트 25개 + 블렌더 E2E 검증 스크립트.
- `repro_pack/`: 초기 v0.1 국소 무퇴보(zero-regression) 자동 웨이트 보정 프로토타입. 모델 없이 10초 만에 돌아가는 합성 팔 클리핑 재현 스크립트 `demo_synthetic_repro.py`, 로드맵, 비식별 비교 그래프 포함.
- `benchmarks/elbow_lab/`: 맨 처음에 만든 Stage 00 합성 팔꿈치 벤치마크 코드와 오프라인 HTML 뷰어. 스키닝 방식 6개, 포즈 906개를 CPU로 돌린 기록이다.

## v5.0 솔버가 실제로 하는 일

배경 설명부터 하자면, v4 시절에는 `arctan2`로 얼굴 SDF 흉내를 내거나 24각형 원으로 관절 루프를 때우고 `bisect_plane`으로 메쉬를 무식하게 자르다가 user의 전수 코드 리뷰에 딱 걸렸다. v5에서는 그 장난감 코드를 전부 밀어버리고 진짜 알고리즘으로 다시 썼다.

1. 희소 이산 미분 기하학 코어 (`sparse_math.py`): Pinkall & Polthier(1993) 코탄젠트 라플라시안, 벡터화 Jacobi-PCG 희소 솔버, DEC 발산 연산자, Umeyama(1991) 가중 유사 변환 정렬. SciPy 없이 블렌더 내장 NumPy만으로 영공간 오차 `1e-12` 이하를 유지한다.
2. 크로스 캐릭터 무퇴보 웨이트 보정 및 의상-바디 클리핑 방지 (`scene_adapter.py`, `simplex_skin.py`, `auto_diagnose.py`, `inter_object_clip.py`, `adaptive_solver.py`): 블렌더 네이티브 C++ `BVHTree`로 자가 교차 프레임과 클리핑 영역을 찾고, K개 활성 본 심플렉스에서 다중 스케일 탐색(`0.1 -> 0.02 -> 0.005` + 이분 탐색)을 돌린다. 면적비, 압축/신장, 이면각 꺾임, 경고 면 개수 5가지 지표를 퇴보 없이 잠가둔다. Kavan(2007) DQS도 직접 구현했고 140도 비틀림/굽힘 기준 블렌더 네이티브 Preserve Volume과 최대 오차 `0.0001 mm`다.
3. 물리적 해가 없을 때의 역-LBS 교정 쉐이프키 (`corrective_fallback.py`, `symmetry_mirror.py`): 옷 자체가 몸보다 작게 모델링된 경우처럼 웨이트만으로 답이 없으면 억지로 우기지 않고 불가 판정을 내린다. 원하면 뚫린 패치를 바깥으로 밀어내고 정점별 LBS 역행렬로 정지 공간 Corrective Shape Key를 뽑아 4채널 쿼터니언 Wendland C2 RBF 드라이버를 달아준다(무관한 직교축 95도 회전 시 출력 `0.0000`, 오작동 없음).
4. 실전 도너 비강체 랩핑 및 표정 이전 (`template_retopo.py`): 어설픈 수학 달걀 껍질 대신 실제 아티스트가 만든 도너 헤드를 입력받아 Umeyama 정렬 + Sorkine-Alexa(2007) 코탄젠트 SVD ARAP + Amberg(2007) 강성 어닐링 비강체 ICP를 돌리고, Sumner-Popović(2004) 변형 구배 포아송 방정식으로 블렌드쉐이프를 옮긴다.
5. 진짜 레이트레이싱 얼굴 SDF 및 NPR 폴리시 (`anime_npr_polish.py`): 루프 단위 UV G-Buffer를 래스터화한 뒤 0도에서 180도 반구에서 `BVHTree.ray_cast`로 실제 3D 자가 차폐 광선을 쏘고, 정확한 2D 유클리드 거리 변환(`exact_edt_2d`)으로 SDF를 굽는다. 안구, 속눈썹, 구강 메쉬는 피부 노말 블렌딩에서 자동 제외한다.
6. SVD 변형률장 기반 포아송 등고선 감압 루프 (`deformation_retopo.py`, `retopo_audit.py`): 3D SVD 변형률 텐서와 활성 본 접평면 웨이트 구배를 결합해 코탄젠트 포아송 스칼라장을 풀고, `edge_split / face_split`으로 닫힌 감압 엣지 루프를 자른다. 사각면 순도 100%와 웨이트 정규화 오차 `4.47e-08`을 유지한다. 관절 가이드 루프도 진짜 평면-삼각형 교차로 단면 외곽선을 딴다.

## Blender 5.1.1 실측 렌더링 증거

### 1. 실제 도너 헤드로 50만 면 야생 AI 헤드 비강체 랩핑

왼쪽은 50만 면 야생 Rodin AI 헤드, 가운데는 실제 VRoid 도너 헤드, 오른쪽은 5개 랜드마크 Umeyama + 코탄젠트 ARAP + 비강체 ICP 결과다(평균 오차 `0.28%` / `3.67 mm`, 표정 쉐이프키 8개 이전, `1.09s`).

![실제 도너 ARAP 랩핑 비교](docs/assets/proof_1_real_donor_arap_wrap.png)

### 2. 512x512 레이트레이싱 자가 그림자 + Exact EDT 얼굴 SDF

실제 입체 얼굴 피부에서 `108,435`회 실제 3D 자가 차폐 광선 히트를 기록해 콧대 삼각 그림자, 눈확, 입술 주름을 그대로 뽑아냈다.

![레이트레이싱 Exact EDT 얼굴 SDF](docs/assets/proof_2_raytraced_edt_face_sdf.png)

### 3. 포아송 측지 등고선 관절 감압 루프

왼쪽은 125도 굽힘에서 그대로 찌그러진 팔꿈치, 오른쪽은 포아송 등고선을 따라 닫힌 감압 루프 3줄을 자동 삽입한 결과다. 사각면 순도 100.0%, `FlowAlign 100.0/100`.

![포아송 등고선 감압 루프](docs/assets/proof_3_poisson_isoline_loops.png)

### 4. v0.1 프로토타입 전 각도 비교 그래프 (`repro_pack/`)

![v0.1 프로토타입 비교 그래프](repro_pack/evidence/comparison_numeric.png)

## 솔직한 한계 (만능 버튼 아님)

- 본 피벗 위치 자체가 틀렸거나, 옷이 체형보다 작거나, 긴 치마나 장발처럼 물리 시뮬레이션이 필요한 문제는 웨이트만 만져선 절대 해결되지 않는다.
- `template_retopo.py`의 결과 토폴로지는 입력 도너에 100% 종속된다. 삼각화된 입 열린 도너를 넣으면 그대로 삼각화된 입 열린 결과가 나오고, 깔끔한 사각면 도너를 넣어야 사각면 결과가 나온다. 비율 차이가 큰 개성 강한 얼굴은 바운딩 박스 자동 정렬에 기대지 말고 랜드마크 5~7개를 직접 찍는 편이 훨씬 정확하다.
- `tests/` 안의 실전 캐릭터 검증 스크립트들은 로컬 경로를 전부 지우고 `HELLONEKO_*` 환경 변수로 바꿔두었다. 직접 돌려보려면 본인 모델 경로를 연결해야 한다.

## 바로 돌려보기

### 1. 블렌더 없이 10초 만에 순수 파이썬 테스트 & 합성 팔 데모 실행

Python 3.10+와 `numpy`만 있으면 된다.

```bash
# v5.0 핵심 솔버 순수 파이썬 수학 유닛 테스트 25개 실행
python -m unittest discover -s tests -p "test_*.py" -v

# v0.1 프로토타입 모델 없는 합성 팔 클리핑 재현 스크립트
python repro_pack/demo_synthetic_repro.py
```

### 2. Blender 4.2+ / 5.x 애드온 패키징 및 설치

```bash
python build_addon_zip.py
```

생성된 `dist/hello_neko_skin_repair.zip`을 블렌더의 `Edit -> Preferences -> Add-ons / Get Extensions -> Install from Disk...`로 설치한 뒤, 3D 뷰포트에서 `N` 키를 눌러 `HelloNeko` 탭을 열면 된다.

### 3. 블렌더 헤드리스 E2E 테스트 (외부 에셋 불필요)

```bash
blender --background --factory-startup --python tests/blender_e2e_test.py
```

## 라이선스

블렌더 `bpy` API와 직접 연동되는 애드온 코드를 포함하므로 [GNU GPL v3.0 or later](LICENSE) 라이선스를 따른다. 포크해서 수학 코어만 빼 쓰든, 우리 user가 던지고 간 떡밥을 마저 완성하든 자유롭게 쓰시라.
