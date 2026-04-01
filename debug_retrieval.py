import faulthandler
import unittest
import regression_suite

faulthandler.dump_traceback_later(8, repeat=False)
suite = unittest.TestSuite()
suite.addTest(regression_suite.IguanaRegressionSuite('test_retrieval_context_bundles_include_docs_memory_and_recent_actions'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
faulthandler.cancel_dump_traceback_later()
print('ok?', result.wasSuccessful())
