import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("compat", Path(__file__).with_name("k50pro-nomount-compat.py"))
compat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compat)

SOURCE = '''static struct kobject *mod_kobj_parent_backup;
static int nomount_init(void)
{
#ifdef MODULE
    mod_kobj_parent_backup = THIS_MODULE->mkobj.kobj.parent;
    kobject_del(&THIS_MODULE->mkobj.kobj);
#endif
    return 0;
}
static void nomount_exit(void)
{
#ifdef MODULE
    if (!THIS_MODULE->mkobj.kobj.state_in_sysfs) {
        int ret = kobject_add(&THIS_MODULE->mkobj.kobj, mod_kobj_parent_backup, "%s", THIS_MODULE->name);
    }
#endif
}
'''


class NoMountCompatTests(unittest.TestCase):
    def test_builtin_fix_is_exact_and_idempotent(self):
        fixed, status = compat.transform(SOURCE)
        self.assertEqual(status, "GUARDED_MODULE_ONLY_DECLARATION")
        self.assertEqual(fixed, SOURCE.replace(compat.DECL, compat.GUARDED, 1))
        self.assertEqual(compat.transform(fixed), (fixed, "ALREADY_GUARDED"))

    def test_old_source_unchanged(self):
        self.assertEqual(compat.transform("int old;\n"), ("int old;\n", "NOT_PRESENT"))

    def test_unexpected_usage_rejected(self):
        for source in (SOURCE.replace("#ifdef MODULE", "#ifdef OTHER", 1),
                       SOURCE + "\nuse(mod_kobj_parent_backup);\n",
                       SOURCE.replace("static struct kobject *", "struct kobject *")):
            with self.assertRaises(ValueError):
                compat.transform(source)


if __name__ == "__main__":
    unittest.main()
