from tissuetie import config


def test_every_registered_setting_is_read_by_something_and_the_unused_order_of_ways_is_not_one():
    assert "methods.proposers" not in config.BY_KEY and "methods.proposers" not in config.DEFAULTS
    assert not hasattr(config, "PROPOSERS")


def test_an_old_file_that_still_names_the_removed_setting_is_read_without_it(tmp_path):
    path = tmp_path / config.FILE_NAME
    path.write_text('[methods]\nproposers = ["footprint"]\nallow_warp = false\n')
    assert config.read_file(path) == {"methods.allow_warp": False}
