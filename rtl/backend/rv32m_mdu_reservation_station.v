`timescale 1ns/1ps
`include "rv32im_defs.vh"

// One-entry MDU reservation station.  It holds a tagged multiply/divide
// issue packet until the shared iterative unit accepts it.
module rv32m_mdu_reservation_station #(
    parameter integer TAG_WIDTH = `RV32IM_ROB_TAG_WIDTH_DEFAULT,
    parameter integer PHYS_ADDR_WIDTH = `RV32IM_PHYS_REG_ADDR_WIDTH_DEFAULT,
    parameter integer DIVZERO_REMAINDER_REUSE = 0,
    parameter integer PREFIX_SIGN_CORRECTION = 0,
    parameter integer OWNED_STEP = 0,
    parameter integer QUALIFIED_ISSUE_CLASS = 0,
    parameter integer ROB_ENTRIES = `RV32IM_ROB_ENTRIES_DEFAULT,
    parameter integer SELECTIVE_RECOVERY = 0,
    parameter RECOVERY_OLDER_ISSUE = 0,
    parameter ISSUE_RECOVERY_PREDECODE = 0,
    parameter integer RECOVERY_WIDTH = 1+2*((ROB_ENTRIES<=1)?1:$clog2(ROB_ENTRIES))+$clog2(ROB_ENTRIES+1)
) (
    input  wire                         clk_i,
    input  wire                         reset_i,
    input  wire                         flush_i,
    input  wire [RECOVERY_WIDTH-1:0]    recovery_packet_i,
    input  wire                         issue_valid_i,
    input  wire                         issue_cancel_i,
    output wire                         issue_ready_o,
    input  wire [`RV32IM_OP_WIDTH-1:0]  issue_op_i,
    input  wire [31:0]                  issue_src1_i,
    input  wire [31:0]                  issue_src2_i,
    input  wire [TAG_WIDTH-1:0]         issue_rob_tag_i,
    input  wire [PHYS_ADDR_WIDTH-1:0]   issue_phys_rd_i,
    input  wire                         issue_target_live_i,
    output wire                         completion_valid_o,
    input  wire                         completion_ready_i,
    output wire [31:0]                  completion_value_o,
    output wire [TAG_WIDTH-1:0]         completion_rob_tag_o,
    output wire [PHYS_ADDR_WIDTH-1:0]   completion_phys_rd_o,
    output wire                         completion_rd_we_o,
    output wire                         busy_o,
    input  wire                         live_tag_valid_i,
    input  wire [TAG_WIDTH-1:0]         live_tag_i
);
    reg pending_valid;
    wire [`RV32IM_OP_WIDTH-1:0] pending_op;
    wire [31:0] pending_src1, pending_src2;
    wire [TAG_WIDTH-1:0] pending_tag;
    wire [PHYS_ADDR_WIDTH-1:0] pending_phys;
    wire pending_live;
    wire unit_occupied;
    wire [2*RECOVERY_WIDTH-1:0] recovery_views;

    rv32_frequency_control_tree #(.WIDTH(RECOVERY_WIDTH),.LEAVES(2)) recovery_tree (
        .signal_i(recovery_packet_i),.views_o(recovery_views));
    wire pending_cancel;
    rv32_execution_recovery_cancel #(.TAG_WIDTH(TAG_WIDTH),.ROB_ENTRIES(ROB_ENTRIES),
        .ENABLED(SELECTIVE_RECOVERY),.KILL_BRANCH(0)) pending_cancel_guard (
        .packet_i(recovery_views[0 +: RECOVERY_WIDTH]),.active_i(pending_valid),.tag_i(pending_tag),.cancel_o(pending_cancel));

    wire issue_is_mul = (issue_op_i == `RV32IM_OP_MUL) || (issue_op_i == `RV32IM_OP_MULH) ||
        (issue_op_i == `RV32IM_OP_MULHSU) || (issue_op_i == `RV32IM_OP_MULHU);
    wire issue_is_div = (issue_op_i == `RV32IM_OP_DIV) || (issue_op_i == `RV32IM_OP_DIVU) ||
        (issue_op_i == `RV32IM_OP_REM) || (issue_op_i == `RV32IM_OP_REMU);
    wire unit_req_valid = pending_valid && !pending_cancel;
    wire unit_req_ready;
    wire unit_req_fire = unit_req_valid && unit_req_ready;
    wire unit_resp_valid;
    wire [31:0] unit_value;
    wire [TAG_WIDTH-1:0] unit_tag;
    wire [PHYS_ADDR_WIDTH-1:0] unit_phys;
    wire unit_rd_we;

    wire issue_cancel;
    generate if(ISSUE_RECOVERY_PREDECODE!=0 && SELECTIVE_RECOVERY!=0) begin:g_predecoded_issue_cancel
        // The caller carries the same registered-packet age predicate with
        // the selected payload. Qualify it with this unit's actual valid.
        assign issue_cancel=issue_valid_i && issue_cancel_i;
    end else begin:g_original_issue_cancel
    rv32_execution_recovery_cancel #(.TAG_WIDTH(TAG_WIDTH),.ROB_ENTRIES(ROB_ENTRIES),
        .ENABLED(SELECTIVE_RECOVERY),.KILL_BRANCH(1)) issue_cancel_guard (
        .packet_i(recovery_views[0 +: RECOVERY_WIDTH]),
        .active_i(issue_valid_i),.tag_i(issue_rob_tag_i),.cancel_o(issue_cancel));
    end endgenerate
    // The shared caller selects only actual M-class packets and supplies an
    // all-zero packet when no issue event owns it. This certifies the original
    // class predicate on every cycle, including invalid/blocked cycles.
    wire accepted_issue_class=(QUALIFIED_ISSUE_CLASS!=0)?issue_valid_i:(issue_is_mul || issue_is_div);
    // synthesis translate_off
    always @(posedge clk_i) if(!reset_i && QUALIFIED_ISSUE_CLASS!=0) begin
        if((issue_is_mul || issue_is_div)!==issue_valid_i)
            $fatal(1,"Private MDU issue class differs from original including idle packet");
    end
    // synthesis translate_on
    assign issue_ready_o = !flush_i &&
                           (!(SELECTIVE_RECOVERY != 0) || !recovery_packet_i[RECOVERY_WIDTH-1] ||
                            ((RECOVERY_OLDER_ISSUE!=0) && !issue_cancel)) &&
                           (!pending_valid || unit_req_fire ||
                            ((RECOVERY_OLDER_ISSUE!=0) && pending_cancel)) &&
                           accepted_issue_class;
    assign completion_valid_o = unit_resp_valid;
    assign busy_o = pending_valid || unit_occupied;
    localparam integer COMPLETION_PAYLOAD_WIDTH=33+TAG_WIDTH+PHYS_ADDR_WIDTH;
    localparam integer COMPLETION_WORDS=(COMPLETION_PAYLOAD_WIDTH+15)/16;
    wire [COMPLETION_PAYLOAD_WIDTH-1:0] unit_payload={unit_value,unit_tag,unit_phys,unit_rd_we};
    wire [COMPLETION_PAYLOAD_WIDTH-1:0] completion_payload;
    wire [COMPLETION_WORDS-1:0] completion_source_views;
    assign {completion_value_o,completion_rob_tag_o,completion_phys_rd_o,completion_rd_we_o}=completion_payload;
    rv32_frequency_control_tree #(.LEAVES(COMPLETION_WORDS)) completion_source_tree (
        .signal_i(unit_resp_valid),.views_o(completion_source_views));
    for(genvar word=0;word<COMPLETION_WORDS;word=word+1) begin:g_completion_word
        localparam integer LOW=word*16;
        localparam integer BITS=(COMPLETION_PAYLOAD_WIDTH-LOW>=16)?16:COMPLETION_PAYLOAD_WIDTH-LOW;
        assign completion_payload[LOW +: BITS]=completion_source_views[word]?
            unit_payload[LOW +: BITS]:{BITS{1'b0}};
    end

    generate begin : gen_unified_mdu
        rv32m_mdu_iterative #(
            .TAG_WIDTH(TAG_WIDTH), .PHYS_ADDR_WIDTH(PHYS_ADDR_WIDTH), .ROB_ENTRIES(ROB_ENTRIES),
            .SELECTIVE_RECOVERY(SELECTIVE_RECOVERY), .PREFIX_SIGN_CORRECTION(PREFIX_SIGN_CORRECTION),
            .DIVZERO_REMAINDER_REUSE(DIVZERO_REMAINDER_REUSE), .OWNED_STEP(OWNED_STEP)
        ) unified (
            .clk_i(clk_i), .reset_i(reset_i), .flush_i(flush_i),
            .recovery_packet_i(recovery_views[RECOVERY_WIDTH +: RECOVERY_WIDTH]), .occupied_o(unit_occupied),
            .req_valid_i(unit_req_valid), .req_ready_o(unit_req_ready),
            .req_op_i(pending_op), .req_src1_i(pending_src1), .req_src2_i(pending_src2),
            .req_rob_tag_i(pending_tag), .req_phys_rd_i(pending_phys), .req_target_live_i(pending_live),
            .resp_valid_o(unit_resp_valid), .resp_ready_i(completion_ready_i), .resp_value_o(unit_value),
            .resp_rob_tag_o(unit_tag), .resp_phys_rd_o(unit_phys), .resp_rd_we_o(unit_rd_we),
            .live_tag_valid_i(live_tag_valid_i), .live_tag_i(live_tag_i)
        );
    end endgenerate

    // The existing one-entry buffer refills on the original issue edge.
    // Clear and capture are mutually exclusive, with payload reset retained.
    localparam integer LAUNCH_PAYLOAD_WIDTH=`RV32IM_OP_WIDTH+65+TAG_WIDTH+PHYS_ADDR_WIDTH;
    wire launch_clear=reset_i || flush_i;
    wire launch_capture=!launch_clear && issue_valid_i && issue_ready_o;
    wire launch_write;
    wire [LAUNCH_PAYLOAD_WIDTH-1:0] launch_next,launch_payload;
    assign {pending_op,pending_src1,pending_src2,pending_tag,pending_phys,pending_live}=launch_payload;
    rv32_frequency_event_select #(.WIDTH(LAUNCH_PAYLOAD_WIDTH),.EVENTS(2),.PRIORITY(0)) launch_selector (
        .events_i({launch_clear,launch_capture}),
        .values_i({{LAUNCH_PAYLOAD_WIDTH{1'b0}},
                   {issue_op_i,issue_src1_i,issue_src2_i,issue_rob_tag_i,issue_phys_rd_i,issue_target_live_i}}),
        .write_o(launch_write),.value_o(launch_next));
    rv32_frequency_word_bank #(.WIDTH(LAUNCH_PAYLOAD_WIDTH)) launch_owner (
        .clk_i(clk_i),.write_i(launch_write),.data_i(launch_next),.data_o(launch_payload));

    always @(posedge clk_i) begin
        if (launch_clear)
            pending_valid <= 1'b0;
        else if (launch_capture)
            pending_valid <= 1'b1;
        else if (pending_cancel || unit_req_fire)
            pending_valid <= 1'b0;
    end
endmodule
