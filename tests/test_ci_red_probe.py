# Throwaway: proves the tests workflow goes red. Reverted in the next commit.
def test_ci_must_fail():
    assert False, "deliberate failure to show the workflow is red"
