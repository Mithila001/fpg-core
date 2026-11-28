from multiprocessing import current_process

from fpg_lab.main import main

if __name__ == "__main__" or (
    __name__ == "__mp_main__" and current_process().name != "P02ACompute"
):
    main()
