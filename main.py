import importlib

import project

if __name__ == '__main__':
    importlib.import_module(f'{project.PACKAGE}.server').main()
