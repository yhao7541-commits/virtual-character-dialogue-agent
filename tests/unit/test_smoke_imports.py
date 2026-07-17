def test_core_packages_are_importable() -> None:
    import app
    import app.agent
    import app.main
    import app.skills
    import harness

    assert app.main.app is not None
    assert callable(app.main.create_app)
    assert callable(app.main.register_middleware)
    assert callable(app.main.register_routers)
    assert app.__name__ == "app"
    assert harness.__name__ == "harness"

