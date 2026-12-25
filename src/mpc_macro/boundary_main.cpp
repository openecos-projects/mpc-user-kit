// Verilator's default main also exits successfully when the event queue
// drains. Boundary tests must explicitly finish after their last check.
#include "VMpcBoundary.h"
#include <cstdio>
#include <cstdlib>

int main(int argc, char** argv) {
    VerilatedContext context;
    context.threads(1);
    context.commandArgs(argc, argv);
#if VM_TRACE
    context.traceEverOn(true);
#endif
    VMpcBoundary bench{&context, ""};
    while (!context.gotFinish()) {
        bench.eval();
        if (context.gotFinish() || !bench.eventsPending()) break;
        context.time(bench.nextTimeSlot());
    }
    // A final block cannot turn an exhausted queue into a successful run.
    const bool finished = context.gotFinish();
    if (!finished) {
        std::fprintf(stderr, "boundary test ended without $finish (no events left)\n");
        std::fflush(stderr);
    }
    bench.final();
    return finished && !context.gotError() ? EXIT_SUCCESS : EXIT_FAILURE;
}
