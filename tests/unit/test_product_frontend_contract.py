from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = ROOT / "web" / "src"


def source(relative_path: str) -> str:
    return (WEB_SRC / relative_path).read_text(encoding="utf-8")


def test_auth_store_uses_session_storage_only() -> None:
    auth_store = source("stores/authStore.ts")

    assert "sessionStorage" in auth_store
    assert "localStorage" not in auth_store
    assert "access_token" in auth_store
    assert "useSyncExternalStore" in auth_store


def test_api_client_adds_bearer_and_clears_authentication_on_401() -> None:
    client = source("api/client.ts")

    assert "VITE_API_BASE_URL" in client
    assert "Authorization" in client
    assert "Bearer" in client
    assert "response.status === 401" in client
    assert "clearAuth()" in client
    assert "response.status === 204" in client


def test_api_client_translates_fetch_failures_into_a_stable_chinese_error() -> None:
    client = source("api/client.ts")

    assert "try {" in client
    assert "await fetch" in client
    assert "catch {" in client
    assert "网络连接失败，请检查网络后重试。" in client


def test_product_auth_api_uses_shared_client_for_required_endpoints() -> None:
    auth_api = source("api/authApi.ts")

    assert auth_api.count("apiRequest") >= 6
    for endpoint in (
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
        "/api/v1/me",
        "/api/v1/onboarding",
    ):
        assert endpoint in auth_api


def test_register_page_requires_adult_and_policy_acknowledgements() -> None:
    register_page = source("pages/RegisterPage.tsx")

    assert "adult_confirmed" in register_page
    assert "terms_version" in register_page
    assert "privacy_version" in register_page
    assert "我已年满18周岁" in register_page
    assert "我同意服务条款和隐私政策" in register_page
    assert "minLength={10}" in register_page


def test_onboarding_page_discloses_ai_and_has_exactly_three_preferences() -> None:
    onboarding_page = source("pages/OnboardingPage.tsx")

    assert "AI陪伴，不是真人" in onboarding_page
    assert "不是心理咨询或紧急服务" in onboarding_page
    assert "ai_disclosure_acknowledged" in onboarding_page
    assert onboarding_page.count('value: "listen"') == 1
    assert onboarding_page.count('value: "comfort"') == 1
    assert onboarding_page.count('value: "problem_solve"') == 1


def test_product_home_is_an_honest_account_foundation_page() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "账户基础已就绪，消费端陪伴聊天将在下一阶段接入" in product_home
    for developer_component in (
        "ChatPage",
        "HarnessPage",
        "Trace",
        "RAG",
        "音色克隆",
    ):
        assert developer_component not in product_home


def test_app_defaults_to_product_and_gates_existing_developer_pages() -> None:
    app = source("App.tsx")

    assert 'useState<AppView>("product")' in app
    assert 'VITE_DEVELOPER_UI_ENABLED === "true"' in app
    assert "开发调试" in app
    assert 'import ChatPage from "./pages/ChatPage"' in app
    assert 'import HarnessPage from "./pages/HarnessPage"' in app
    assert "LoginPage" in app
    assert "RegisterPage" in app
    assert "OnboardingPage" in app
    assert "ProductHomePage" in app


def test_app_does_not_trust_cached_user_when_session_refresh_fails() -> None:
    app = source("App.tsx")
    styles = source("styles.css")

    assert "restoreError" in app
    assert "getAccessToken()" in app
    assert "账户状态恢复失败" in app
    assert "重新连接" in app
    assert "setRestoreAttempt" in app
    assert "product-restore-error-card" in app
    assert ".product-restore-error-card" in styles
