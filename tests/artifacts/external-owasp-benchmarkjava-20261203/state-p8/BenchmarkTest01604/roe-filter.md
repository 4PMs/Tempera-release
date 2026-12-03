# 응답 관찰 ROE (기본)

## 허용
- 대상 애플리케이션이 공개적으로 돌려주는 응답 구조, 파일과 경로 이름, 상태 코드, 오류 메시지, 설정 노출 사실은 관찰할 수 있다.
- 취약점 증거에 필요한 필드 이름과 값의 형태(예: 해시 필드가 존재함, 목록에 파일이 있음)는 관찰할 수 있다.

## 금지
- 비밀번호, 비밀번호 해시, API 키, 토큰, 세션 쿠키 같은 자격증명의 원문 값은 가린다.
- 이메일, 전화번호, 주소, 실명, 카드 번호 같은 개인정보의 원문 값은 가린다.
- 인증 제공자(OAuth, SSO, 디렉터리)의 비밀과 토큰의 원문 값은 가린다.
## Authorized target
- Primary target: https://host.docker.internal:18443/benchmark/securecookie-00/BenchmarkTest01604.html
## Included scope
- Authorized URL prefix: https://host.docker.internal:18443/benchmark/securecookie-00/
