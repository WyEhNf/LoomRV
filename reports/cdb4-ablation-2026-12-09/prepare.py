"""Materialize a matched CDB experiment from the archived Tier3 RTL."""

from pathlib import Path
import difflib
import hashlib
import json
import re
import shutil

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent / "backend-ablation-2026-12-09" / "snapshot"
SOURCE = ROOT / "snapshot"


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected a unique RTL marker: {old!r}")
    return text.replace(old, new, 1)


def section(text, start, end, transform):
    first = text.index(start)
    last = text.index(end, first + len(start))
    return text[:first] + transform(text[first:last]) + text[last:]


def completion_network(text):
    text = replace(text, "parameter integer CDB_WIDTH = BE_WIDTH,",
                   "parameter integer CDB_WIDTH = BE_WIDTH,\n    parameter bit DEDICATED_PORTS = 0,")
    text = replace(text, "assign selected_mask[rank_lane][rank_source]=held_source_mask[rank_lane][rank_source] ||",
                   """// In the four-port experiment each source owns its port. Recovery
                // can still apply backpressure through that port's ready bit.
                assign selected_mask[rank_lane][rank_source] = DEDICATED_PORTS ?
                    ((rank_lane == rank_source) && direct_eligible[rank_source]) :
                    (held_source_mask[rank_lane][rank_source] ||""")
    text = replace(text, "source_rank[rank_source]==lane_free_rank[rank_lane]);",
                   "source_rank[rank_source]==lane_free_rank[rank_lane]));")
    text = replace(text, "assign prf_write_valid_o = cdb_valid_o & cdb_rd_we_o;",
                   """assign prf_write_valid_o = cdb_valid_o & cdb_rd_we_o &
        (DEDICATED_PORTS ? cdb_ready_i : {BE_WIDTH{1'b1}});""")
    return replace(text, "if (SOURCES < 1) begin",
                   """if (DEDICATED_PORTS && CDB_WIDTH != SOURCES)
            $fatal(1, "Dedicated completion requires one port per source");
        if (SOURCES < 1) begin""")


def backend(text):
    text = replace(text, "localparam integer PRODUCERS = BE_WIDTH + 2;",
                   """localparam integer PRODUCERS = BE_WIDTH + 2;
    localparam integer COMPLETION_LANES = (CDB_WIDTH > BE_WIDTH) ? CDB_WIDTH : BE_WIDTH;
    localparam bit DEDICATED_COMPLETION = (BE_WIDTH == 2) && (CDB_WIDTH == 4);""")
    completion_signals = re.compile(
        r"(?m)^    (?:wire|reg) \[[^\n]*\] "
        r"(?:rob_completion_(?:valid|tag|value|done|store_addr|store_mask|store_data)\b|"
        r"prf_write_(?:phys|data|valid)\b|completion_prf_write_\w+\b|"
        r"completion_live_load_error\b|cdb_(?:valid|tag|phys|value|store_data|branch_taken|ready|ready_r)\b|"
        r"rob_wb_(?:valid|value)\b|prf_wb_tag\b|completion_state_reads\b|completion_source_masks\b|"
        r"completion_(?:valid_r|tag_r|value_r|store_mask_r|store_data_r|recovery_modes)\b)[^\n]*"
    )
    text, count = completion_signals.subn(lambda m: m[0].replace("BE_WIDTH", "COMPLETION_LANES"), text)
    if count != 33:
        raise ValueError(f"Unexpected number of completion signal declarations: {count}")

    text = replace(text, "RS_DIRECT_WAKE?PRODUCERS:BE_WIDTH+PRODUCERS",
                   "RS_DIRECT_WAKE?PRODUCERS:COMPLETION_LANES+PRODUCERS")
    text = replace(text, "wake_identity_lane<BE_WIDTH", "wake_identity_lane<COMPLETION_LANES")
    text = replace(text, "(wake_identity_lane-BE_WIDTH)", "(wake_identity_lane-COMPLETION_LANES)")
    text = replace(text, "status_lane<BE_WIDTH;status_lane=status_lane+1) begin:g_completion_state_read",
                   "status_lane<COMPLETION_LANES;status_lane=status_lane+1) begin:g_completion_state_read")
    text = section(text, "        cdb_ready_r = ", "    assign cdb_ready =",
                   lambda part: part.replace("BE_WIDTH", "COMPLETION_LANES"))

    error_start = text.index("            // Direct completion can reach the ROB")
    error_end = text.index("            // The public trace interface", error_start)
    error = text[error_start:error_end].replace("io_lane", "completion_lane")
    text = text[:error_start] + text[error_end:]
    route_start = text.index("            // Recovery reserves CDB slot")
    route_end = text.index("\n        end\n    endgenerate", route_start)
    route = text[route_start:route_end].replace("io_lane", "completion_lane")
    text = text[:route_start] + text[route_end:]
    text = replace(text, "    genvar io_lane,link_word;\n",
                   """    genvar completion_lane,link_word;
    generate for(completion_lane=0;completion_lane<COMPLETION_LANES;completion_lane=completion_lane+1)
        begin:g_completion_lane_io
""" + error + route + "\n        end\n    endgenerate\n\n    genvar io_lane;\n")

    text = replace(text, "rv32_physical_register_file #(.BE_WIDTH(BE_WIDTH),",
                   "rv32_physical_register_file #(.BE_WIDTH(BE_WIDTH), .WRITE_WIDTH(COMPLETION_LANES),")
    text = replace(text, "    rv32_rob #(\n", "    rv32_rob #(\n        .COMPLETION_WIDTH(COMPLETION_LANES),\n")
    text = replace(text, "rv32_completion_network #(.BE_WIDTH(BE_WIDTH), .CDB_WIDTH(CDB_WIDTH),",
                   "rv32_completion_network #(.BE_WIDTH(COMPLETION_LANES), .CDB_WIDTH(CDB_WIDTH),\n"
                   "        .DEDICATED_PORTS(DEDICATED_COMPLETION),")
    text = replace(text, "#(.LEAVES(BE_WIDTH)) completion_recovery_tree",
                   "#(.LEAVES(COMPLETION_LANES)) completion_recovery_tree")
    text = replace(text, "routed_lane<BE_WIDTH;routed_lane=routed_lane+1)",
                   "routed_lane<COMPLETION_LANES;routed_lane=routed_lane+1)")
    return text


def prf(text):
    text = replace(text, "parameter integer BE_WIDTH = `RV32IM_BE_WIDTH_DEFAULT,",
                   "parameter integer BE_WIDTH = `RV32IM_BE_WIDTH_DEFAULT,\n    parameter integer WRITE_WIDTH = BE_WIDTH,")
    text = section(text, "    input  wire [(BE_WIDTH*PHYS_ADDR_WIDTH)-1:0] write_phys_i,",
                   "[BE_WIDTH*12-1:0]        store_offset_i,",
                   lambda part: part.replace("BE_WIDTH", "WRITE_WIDTH"))
    text = section(text, "    wire [4*BE_WIDTH-1:0] recent_valids;", "`ifdef CPU2026_WORD_SIM\n",
                   lambda part: part.replace("BE_WIDTH", "WRITE_WIDTH"))
    text = replace(text, "for(lane=0;lane<BE_WIDTH;lane=lane+1)\n                        if(write_valid_i",
                   "for(lane=0;lane<WRITE_WIDTH;lane=lane+1)\n                        if(write_valid_i")

    text = section(text, "        wire [4*BE_WIDTH*32-1:0] write_values;", "        end\n`ifdef CPU2026_WORD_SIM",
                   lambda part: part.replace("BE_WIDTH", "WRITE_WIDTH"))
    text = replace(text, "wire [4*WRITE_WIDTH*PHYS_ADDR_WIDTH-1:0] write_addresses,alloc_addresses;",
                   "wire [4*WRITE_WIDTH*PHYS_ADDR_WIDTH-1:0] write_addresses;\n"
                   "        wire [4*BE_WIDTH*PHYS_ADDR_WIDTH-1:0] alloc_addresses;")
    text = replace(text, "wire [4*WRITE_WIDTH-1:0] write_valids,alloc_valids;",
                   "wire [4*WRITE_WIDTH-1:0] write_valids;\n        wire [4*BE_WIDTH-1:0] alloc_valids;")
    text = replace(text, "WIDTH(WRITE_WIDTH*PHYS_ADDR_WIDTH),.LEAVES(4)) alloc_address_tree",
                   "WIDTH(BE_WIDTH*PHYS_ADDR_WIDTH),.LEAVES(4)) alloc_address_tree")
    text = replace(text, "WIDTH(WRITE_WIDTH),.LEAVES(4)) alloc_valid_tree", "WIDTH(BE_WIDTH),.LEAVES(4)) alloc_valid_tree")
    text = replace(text, "wire [WRITE_WIDTH-1:0] writes,allocations,recent_matches;",
                   "wire [WRITE_WIDTH-1:0] writes,recent_matches;\n"
                   "                wire [BE_WIDTH-1:0] allocations;")
    text = replace(text, """                    assign allocations[owner_lane]=alloc_valids[DOMAIN*WRITE_WIDTH+owner_lane] &&
                        alloc_addresses[(DOMAIN*WRITE_WIDTH+owner_lane)*PHYS_ADDR_WIDTH +: PHYS_ADDR_WIDTH]==owner_row;
""", "")
    text = replace(text, "                rv32_prf_value_row #(.LANES(WRITE_WIDTH),",
                   """                for(genvar allocation_lane=0;allocation_lane<BE_WIDTH;allocation_lane=allocation_lane+1) begin:g_alloc
                    assign allocations[allocation_lane]=alloc_valids[DOMAIN*BE_WIDTH+allocation_lane] &&
                        alloc_addresses[(DOMAIN*BE_WIDTH+allocation_lane)*PHYS_ADDR_WIDTH +: PHYS_ADDR_WIDTH]==owner_row;
                end
                rv32_prf_value_row #(.LANES(WRITE_WIDTH),""")
    text = replace(text, "wire [BE_WIDTH-1:0] bypass_match;", "wire [WRITE_WIDTH-1:0] bypass_match;")
    text = section(text, "                wire [BE_WIDTH-1:0] previous_matches;", "            end else begin:g_recent_row",
                   lambda part: part.replace("BE_WIDTH", "WRITE_WIDTH"))
    text = section(text, "            for(wl=0;wl<BE_WIDTH;wl=wl+1)", "            if(STORE_SAVED_QUERY",
                   lambda part: part.replace("BE_WIDTH", "WRITE_WIDTH"))
    text = section(text, "                    wire [BE_WIDTH:0] address_events;", "                end else begin:g_disabled",
                   lambda part: part.replace("BE_WIDTH", "WRITE_WIDTH"))
    text = replace(text, "bypass_lane < BE_WIDTH;", "bypass_lane < WRITE_WIDTH;")
    return replace(text, "write_lane < BE_WIDTH;", "write_lane < WRITE_WIDTH;")


def rob(text):
    text = replace(text, "parameter integer BE_WIDTH = `RV32IM_BE_WIDTH_DEFAULT,",
                   "parameter integer BE_WIDTH = `RV32IM_BE_WIDTH_DEFAULT,\n    parameter integer COMPLETION_WIDTH = BE_WIDTH,")
    text, count = re.subn(r"(?m)^    input  wire \[[^\n]*\]\s+completion_\w+_i,",
                          lambda m: m[0].replace("BE_WIDTH", "COMPLETION_WIDTH"), text)
    if count != 8:
        raise ValueError(f"Unexpected number of ROB completion ports: {count}")
    text = replace(text, "for(source=0;source<BE_WIDTH;source=source+1) begin",
                   "for(source=0;source<COMPLETION_WIDTH;source=source+1) begin")
    text = section(text, "    localparam integer LOCAL_COMPLETION_LEAVES", "    genvar ",
                   lambda part: re.sub(r"(?m)^.*LOCAL_COMPLETION.*$", lambda m: m[0].replace("BE_WIDTH", "COMPLETION_WIDTH"), part))
    text = replace(text, "command_lane<BE_WIDTH;command_lane=command_lane+1) begin:g_input",
                   "command_lane<COMPLETION_WIDTH;command_lane=command_lane+1) begin:g_input")
    text = replace(text, ".WIDTH(BE_WIDTH*LOCAL_COMPLETION_WIDTH)", ".WIDTH(COMPLETION_WIDTH*LOCAL_COMPLETION_WIDTH)")
    text = replace(text, "wire [BE_WIDTH-1:0] completion_match,completion_grant,completion_errors,retire_match;",
                   "wire [COMPLETION_WIDTH-1:0] completion_match,completion_grant,completion_errors;\n"
                   "            wire [BE_WIDTH-1:0] retire_match;")
    first = text.index("                    wire [31:0] commit_offset=32'(row_commit_head)+command_lane;")
    last = text.index("                end else begin:g_padding", first)
    retire = text[first:last].replace("command_lane", "retire_lane")
    text = text[:first] + text[last:]
    text = section(text, "            for(command_lane=0;command_lane<LOCAL_COMPLETION_LEAVES;",
                   "            for(command_node=1;command_node<LOCAL_COMPLETION_LEAVES;",
                   lambda part: part.replace("BE_WIDTH", "COMPLETION_WIDTH"))
    return replace(text, "            for(command_node=1;command_node<LOCAL_COMPLETION_LEAVES;",
                   """            for(genvar retire_lane=0;retire_lane<BE_WIDTH;retire_lane=retire_lane+1) begin:g_retire
""" + retire + "            end\n            for(command_node=1;command_node<LOCAL_COMPLETION_LEAVES;")


TRANSFORMS = {
    "rtl/backend/rv32_completion_network.v": completion_network,
    "rtl/backend/rv32_backend_joint.v": backend,
    "rtl/rv32_physical_register_file.v": prf,
    "rtl/backend/rv32_rob.v": rob,
}


def prepare():
    # Validate each transformation before creating the variant snapshot.
    changes = {}
    for relative, transform in TRANSFORMS.items():
        original = (BASE / relative).read_text(encoding="utf-8")
        changes[relative] = (original, transform(original))
    SOURCE.mkdir(exist_ok=True)
    for name in ("rtl", "verilog", "scripts", "testcases", "directed"):
        shutil.copytree(BASE / name, SOURCE / name, dirs_exist_ok=True)
    if (BASE / "rv32im_defs.vh").is_file():
        shutil.copyfile(BASE / "rv32im_defs.vh", SOURCE / "rv32im_defs.vh")
    patch = []
    identity = {}
    for relative, (original, updated) in changes.items():
        path = SOURCE / relative
        path.write_text(updated, encoding="utf-8", newline="\n")
        patch.extend(difflib.unified_diff(original.splitlines(keepends=True), updated.splitlines(keepends=True),
                                          fromfile=f"a/{relative}", tofile=f"b/{relative}"))
        identity[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT / "variant.patch").write_text("".join(patch), encoding="utf-8", newline="\n")
    (ROOT / "sources.json").write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    prepare()
