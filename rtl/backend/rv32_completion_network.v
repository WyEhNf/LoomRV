`timescale 1ns/1ps
`include "rv32im_defs.vh"

// Each producer holds its result until its selected CDB lane accepts it.
// A stalled lane saves the producer identity and tag.
module rv32_completion_network #(
    parameter integer BE_WIDTH = `RV32IM_BE_WIDTH_DEFAULT,
    parameter integer CDB_WIDTH = BE_WIDTH,
    parameter integer SOURCES = 5,
    parameter integer TAG_WIDTH = `RV32IM_ROB_TAG_WIDTH_DEFAULT,
    parameter integer PHYS_ADDR_WIDTH = `RV32IM_PHYS_REG_ADDR_WIDTH_DEFAULT,
    // These optional direct-mode fields may be omitted only by a caller
    // which does not consume the corresponding CDB outputs.
    parameter integer SPLIT_DIRECT_SOURCE = 0,
    parameter integer SPLIT_SOURCE_INDEX = 0,
    parameter integer DIRECT_BRANCH_PAYLOAD = 1,
    parameter DIRECT_STORE_PAYLOAD = 1
) (
    input  wire                         clk_i,
    input  wire                         reset_i,
    input  wire                         flush_i,
    input  wire [TAG_WIDTH+PHYS_ADDR_WIDTH+32-1:0] producer_split_head_i,producer_split_saved_i,
    input  wire producer_split_choice_i,
    input  wire [SOURCES-1:0]           producer_valid_i,
    output reg  [SOURCES-1:0]           producer_ready_o,
    input  wire [(SOURCES*TAG_WIDTH)-1:0] producer_tag_i,
    input  wire [(SOURCES*PHYS_ADDR_WIDTH)-1:0] producer_phys_rd_i,
    input  wire [(SOURCES*32)-1:0]       producer_value_i,
    input  wire [(SOURCES*32)-1:0]       producer_addr_i,
    input  wire [(SOURCES*32)-1:0]       producer_branch_target_i,
    input  wire [(SOURCES*32)-1:0]       producer_store_data_i,
    input  wire [SOURCES-1:0]           producer_rd_we_i,
    input  wire [SOURCES-1:0]           producer_is_store_i,
    input  wire [SOURCES-1:0]           producer_is_branch_i,
    input  wire [SOURCES-1:0]           producer_branch_taken_i,
    input  wire [SOURCES-1:0]           producer_redirect_valid_i,
    input  wire [SOURCES-1:0]           producer_is_memory_i,
    input  wire [SOURCES-1:0]           producer_is_load_i,
    input  wire [SOURCES-1:0]           producer_target_live_i,
    input  wire                         live_tag_valid_i,
    input  wire [TAG_WIDTH-1:0]         live_tag_i,

    output reg  [BE_WIDTH-1:0]          cdb_valid_o,
    input  wire [BE_WIDTH-1:0]          cdb_ready_i,
    output reg  [(BE_WIDTH*TAG_WIDTH)-1:0] cdb_tag_o,
    output reg  [(BE_WIDTH*PHYS_ADDR_WIDTH)-1:0] cdb_phys_rd_o,
    output reg  [(BE_WIDTH*32)-1:0]      cdb_value_o,
    output reg  [(BE_WIDTH*32)-1:0]      cdb_addr_o,
    output reg  [(BE_WIDTH*32)-1:0]      cdb_branch_target_o,
    output reg  [(BE_WIDTH*32)-1:0]      cdb_store_data_o,
    output reg  [BE_WIDTH-1:0]          cdb_rd_we_o,
    output reg  [BE_WIDTH-1:0]          cdb_is_store_o,
    output reg  [BE_WIDTH-1:0]          cdb_is_branch_o,
    output reg  [BE_WIDTH-1:0]          cdb_branch_taken_o,
    output reg  [BE_WIDTH-1:0]          cdb_redirect_valid_o,
    output reg  [BE_WIDTH-1:0]          cdb_is_memory_o,
    output reg  [BE_WIDTH-1:0]          cdb_is_load_o,

    output wire [BE_WIDTH-1:0]          prf_write_valid_o,
    output wire [(BE_WIDTH*TAG_WIDTH)-1:0] prf_write_tag_o,
    output wire [(BE_WIDTH*PHYS_ADDR_WIDTH)-1:0] prf_write_phys_rd_o,
    output wire [(BE_WIDTH*32)-1:0]      prf_write_value_o,
    output wire [BE_WIDTH-1:0]          rob_ready_valid_o,
    output wire [(BE_WIDTH*TAG_WIDTH)-1:0] rob_ready_tag_o,
    output wire [(BE_WIDTH*32)-1:0]      rob_ready_value_o,
    // The direct payload's exact one-hot source grant, including reset/flush
    // qualification. A caller may select current source-side metadata on the
    // same edge; this export does not change arbitration or add state.
    output wire [BE_WIDTH*SOURCES-1:0]   direct_source_mask_o,
    output wire [BE_WIDTH-1:0]          wakeup_valid_o,
    output wire [(BE_WIDTH*TAG_WIDTH)-1:0] wakeup_tag_o,
    output wire [(BE_WIDTH*32)-1:0]      wakeup_value_o
);
    integer source, lane;
    localparam integer SOURCE_WIDTH = (SOURCES <= 1) ? 1 : $clog2(SOURCES);
    reg [SOURCE_WIDTH-1:0] direct_rr_reg, direct_rr_next;
    reg [CDB_WIDTH-1:0] direct_hold_valid;
    reg [SOURCE_WIDTH-1:0] direct_hold_source [0:CDB_WIDTH-1];
    reg [TAG_WIDTH-1:0] direct_hold_tag [0:CDB_WIDTH-1];
    reg [CDB_WIDTH-1:0] direct_selected_valid;
    reg [SOURCE_WIDTH-1:0] direct_selected_source [0:CDB_WIDTH-1];
    wire [SOURCES-1:0] direct_eligible, direct_used;
    integer direct_source, direct_lane;

    integer direct_state_lane;
    initial if((SPLIT_DIRECT_SOURCE!=0 && SPLIT_DIRECT_SOURCE!=1) ||
        (SPLIT_DIRECT_SOURCE!=0 && (SPLIT_SOURCE_INDEX<0 || SPLIT_SOURCE_INDEX>=SOURCES)))
        $fatal(1,"Candidate fold requires a valid producer index");
    wire split_tag_eligible;
    wire [CDB_WIDTH-1:0] split_held_equal;
    wire [CDB_WIDTH*TAG_WIDTH-1:0] split_held_tags;
    for(genvar held_view=0;held_view<CDB_WIDTH;held_view=held_view+1) begin:g_split_held_tag_view
        assign split_held_tags[held_view*TAG_WIDTH +: TAG_WIDTH]=direct_hold_tag[held_view];
    end
    generate if(SPLIT_DIRECT_SOURCE!=0) begin:g_split_tag_class
        rv32_completion_candidate_class #(.TAG_WIDTH(TAG_WIDTH),.LANES(CDB_WIDTH)) classes (
            .head_tag_i(producer_split_head_i[32+PHYS_ADDR_WIDTH +: TAG_WIDTH]),
            .saved_tag_i(producer_split_saved_i[32+PHYS_ADDR_WIDTH +: TAG_WIDTH]),
            .live_tag_i(live_tag_i),.live_valid_i(live_tag_valid_i),
            .head_choice_i(producer_split_choice_i),.held_tags_i(split_held_tags),
            .tag_eligible_o(split_tag_eligible),.held_equal_o(split_held_equal));
`ifndef SYNTHESIS
        always @(posedge clk_i) if(!reset_i) begin
            assert(split_tag_eligible===(producer_tag_i[SPLIT_SOURCE_INDEX*TAG_WIDTH] &&
                (!live_tag_valid_i || producer_tag_i[SPLIT_SOURCE_INDEX*TAG_WIDTH +: TAG_WIDTH]==live_tag_i)))
                else $fatal(1,"Fold changed original valid/full live tag qualification");
            for(integer check_lane=0;check_lane<CDB_WIDTH;check_lane=check_lane+1)
                assert(split_held_equal[check_lane]===
                    (producer_tag_i[SPLIT_SOURCE_INDEX*TAG_WIDTH +: TAG_WIDTH]==direct_hold_tag[check_lane]))
                    else $fatal(1,"Fold changed full held tag comparison");
        end
`endif
    end else begin:g_no_split_tag_class
        assign split_tag_eligible=0;
        assign split_held_equal=0;
    end endgenerate
    // Reserve held sources using static tag comparisons. Each remaining
    // source computes its rank in the round-robin order in parallel. Free
    // lane numbers select ranks, rather than re-scanning a variable-indexed
    // source array once for each lane.
    localparam integer RANK_WIDTH=(SOURCES<=1)?1:$clog2(SOURCES+1);
    localparam integer RANK_LEAVES=1<<$clog2(SOURCES);
    wire [SOURCES-1:0] held_source_mask [0:CDB_WIDTH-1];
    wire [CDB_WIDTH-1:0] held_lane_live;
    wire [SOURCES-1:0] source_above_cursor;
    wire [RANK_WIDTH-1:0] source_rank [0:SOURCES-1];
    wire [RANK_WIDTH-1:0] lane_free_rank [0:CDB_WIDTH-1];
    wire [SOURCES-1:0] selected_mask [0:CDB_WIDTH-1];
    genvar rank_source,rank_other,rank_node,rank_lane,rank_prior_lane;
    generate
        for(rank_source=0;rank_source<SOURCES;rank_source=rank_source+1) begin:g_source_rank
            // Above-cursor sources precede wrapped sources; within
            // either part of the circle static source number determines order.
            assign source_above_cursor[rank_source]=(rank_source>=direct_rr_reg);
            wire tag_eligible;
            if(SPLIT_DIRECT_SOURCE!=0 && rank_source==SPLIT_SOURCE_INDEX) begin:g_split
                assign tag_eligible=split_tag_eligible;
            end else begin:g_original
                assign tag_eligible=producer_tag_i[rank_source*TAG_WIDTH] &&
                    (!live_tag_valid_i || producer_tag_i[rank_source*TAG_WIDTH +: TAG_WIDTH]==live_tag_i);
            end
            assign direct_eligible[rank_source]=producer_valid_i[rank_source] &&
                producer_target_live_i[rank_source] && tag_eligible;
            wire [CDB_WIDTH-1:0] held_here;
            for(rank_prior_lane=0;rank_prior_lane<CDB_WIDTH;rank_prior_lane=rank_prior_lane+1) begin:g_held
                assign held_here[rank_prior_lane]=held_source_mask[rank_prior_lane][rank_source];
            end
            assign direct_used[rank_source]=|held_here;
            wire [RANK_WIDTH-1:0] earlier_count [1:2*RANK_LEAVES-1];
            for(rank_other=0;rank_other<RANK_LEAVES;rank_other=rank_other+1) begin:g_earlier
                if(rank_other<SOURCES) begin:g_source
                    assign earlier_count[RANK_LEAVES+rank_other]=
                        RANK_WIDTH'(direct_eligible[rank_other] && !direct_used[rank_other] &&
                        ((source_above_cursor[rank_other]==source_above_cursor[rank_source]) ?
                         (rank_other<rank_source) : source_above_cursor[rank_other]));
                end else begin:g_padding
                    assign earlier_count[RANK_LEAVES+rank_other]=0;
                end
            end
            for(rank_node=1;rank_node<RANK_LEAVES;rank_node=rank_node+1) begin:g_count
                assign earlier_count[rank_node]=earlier_count[2*rank_node]+earlier_count[2*rank_node+1];
            end
            assign source_rank[rank_source]=earlier_count[1];
        end
        for(rank_lane=0;rank_lane<CDB_WIDTH;rank_lane=rank_lane+1) begin:g_lane_rank
            for(rank_source=0;rank_source<SOURCES;rank_source=rank_source+1) begin:g_held_match
                wire tag_equal;
                if(SPLIT_DIRECT_SOURCE!=0 && rank_source==SPLIT_SOURCE_INDEX) begin:g_split
                    assign tag_equal=split_held_equal[rank_lane];
                end else begin:g_original
                    assign tag_equal=producer_tag_i[rank_source*TAG_WIDTH +: TAG_WIDTH]==direct_hold_tag[rank_lane];
                end
                assign held_source_mask[rank_lane][rank_source]=direct_hold_valid[rank_lane] &&
                    direct_hold_source[rank_lane]==rank_source && direct_eligible[rank_source] && tag_equal;
                assign selected_mask[rank_lane][rank_source]=held_source_mask[rank_lane][rank_source] ||
                    (!held_lane_live[rank_lane] && direct_eligible[rank_source] && !direct_used[rank_source] &&
                     source_rank[rank_source]==lane_free_rank[rank_lane]);
            end
            assign held_lane_live[rank_lane]=|held_source_mask[rank_lane];
            wire [RANK_WIDTH-1:0] free_prefix [0:rank_lane];
            assign free_prefix[0]=0;
            for(rank_prior_lane=0;rank_prior_lane<rank_lane;rank_prior_lane=rank_prior_lane+1) begin:g_free_prefix
                assign free_prefix[rank_prior_lane+1]=free_prefix[rank_prior_lane]+RANK_WIDTH'(!held_lane_live[rank_prior_lane]);
            end
            assign lane_free_rank[rank_lane]=free_prefix[rank_lane];
        end
    endgenerate
    always @* begin
        direct_selected_valid=0;
        direct_rr_next=direct_rr_reg;
        for(direct_lane=0;direct_lane<CDB_WIDTH;direct_lane=direct_lane+1) begin
            direct_selected_source[direct_lane]=0;
            direct_selected_valid[direct_lane]=|selected_mask[direct_lane];
            for(direct_source=0;direct_source<SOURCES;direct_source=direct_source+1)
                direct_selected_source[direct_lane]=SOURCE_WIDTH'(32'(direct_selected_source[direct_lane]) |
                    (32'({SOURCE_WIDTH{selected_mask[direct_lane][direct_source]}}) & direct_source));
            // Retain the exact old cursor rule: last accepted lane wins.
            if(direct_selected_valid[direct_lane] && cdb_ready_i[direct_lane]) begin
                if(32'(direct_selected_source[direct_lane])==SOURCES-1) direct_rr_next=0;
                else direct_rr_next=direct_selected_source[direct_lane]+1'b1;
            end
        end
    end

    localparam integer DIRECT_META_WIDTH=TAG_WIDTH+PHYS_ADDR_WIDTH+7;
    generate for(genvar mask_lane=0;mask_lane<BE_WIDTH;mask_lane=mask_lane+1) begin:g_source_mask
        if(mask_lane<CDB_WIDTH) begin:g_direct
            assign direct_source_mask_o[mask_lane*SOURCES +: SOURCES]=
                selected_mask[mask_lane] & {SOURCES{!reset_i && !flush_i}};
        end else begin:g_unused
            assign direct_source_mask_o[mask_lane*SOURCES +: SOURCES]=0;
        end
    end endgenerate
    wire [DIRECT_META_WIDTH-1:0] direct_meta [0:CDB_WIDTH-1];
    wire [31:0] direct_value [0:CDB_WIDTH-1],direct_target [0:CDB_WIDTH-1];
    wire [63:0] direct_memory [0:CDB_WIDTH-1];
    genvar payload_lane,payload_source,payload_node,payload_word;
    generate for(payload_lane=0;payload_lane<CDB_WIDTH;payload_lane=payload_lane+1) begin:g_direct_payload
        wire [DIRECT_META_WIDTH-1:0] meta_tree [1:2*RANK_LEAVES-1];
        wire [31:0] value_tree [1:2*RANK_LEAVES-1],target_tree [1:2*RANK_LEAVES-1];
        wire [63:0] memory_tree [1:2*RANK_LEAVES-1];
        for(payload_source=0;payload_source<RANK_LEAVES;payload_source=payload_source+1) begin:g_source
            if(payload_source<SOURCES) begin:g_live
                localparam integer DATA_WIDTH=TAG_WIDTH+PHYS_ADDR_WIDTH+4+64+
                    ((DIRECT_BRANCH_PAYLOAD!=0)?35:0)+((DIRECT_STORE_PAYLOAD!=0)?32:0);
                localparam integer WORDS=(DATA_WIDTH+15)/16;
                wire [WORDS-1:0] selected_views;
                wire [DATA_WIDTH-1:0] data;
                if(DIRECT_BRANCH_PAYLOAD!=0) begin:g_branch_1
                    if(DIRECT_STORE_PAYLOAD!=0) begin:g_store_1
                        assign data={producer_tag_i[payload_source*TAG_WIDTH +: TAG_WIDTH],
                        producer_phys_rd_i[payload_source*PHYS_ADDR_WIDTH +: PHYS_ADDR_WIDTH],
                        producer_rd_we_i[payload_source] && !producer_is_store_i[payload_source],
                        producer_is_store_i[payload_source],
                        producer_is_branch_i[payload_source],
                        producer_branch_taken_i[payload_source],
                        producer_redirect_valid_i[payload_source],
                        producer_is_memory_i[payload_source],
                        producer_is_load_i[payload_source],
                        producer_value_i[payload_source*32 +: 32],
                        producer_addr_i[payload_source*32 +: 32],
                        producer_store_data_i[payload_source*32 +: 32],
                        producer_branch_target_i[payload_source*32 +: 32]};
                    end
                    else begin:g_store_0
                        assign data={producer_tag_i[payload_source*TAG_WIDTH +: TAG_WIDTH],
                        producer_phys_rd_i[payload_source*PHYS_ADDR_WIDTH +: PHYS_ADDR_WIDTH],
                        producer_rd_we_i[payload_source] && !producer_is_store_i[payload_source],
                        producer_is_store_i[payload_source],
                        producer_is_branch_i[payload_source],
                        producer_branch_taken_i[payload_source],
                        producer_redirect_valid_i[payload_source],
                        producer_is_memory_i[payload_source],
                        producer_is_load_i[payload_source],
                        producer_value_i[payload_source*32 +: 32],
                        producer_addr_i[payload_source*32 +: 32],
                        producer_branch_target_i[payload_source*32 +: 32]};
                    end
                end
                else begin:g_branch_0
                    if(DIRECT_STORE_PAYLOAD!=0) begin:g_store_1
                        assign data={producer_tag_i[payload_source*TAG_WIDTH +: TAG_WIDTH],
                        producer_phys_rd_i[payload_source*PHYS_ADDR_WIDTH +: PHYS_ADDR_WIDTH],
                        producer_rd_we_i[payload_source] && !producer_is_store_i[payload_source],
                        producer_is_store_i[payload_source],
                        producer_is_memory_i[payload_source],
                        producer_is_load_i[payload_source],
                        producer_value_i[payload_source*32 +: 32],
                        producer_addr_i[payload_source*32 +: 32],
                        producer_store_data_i[payload_source*32 +: 32]};
                    end
                    else begin:g_store_0
                        assign data={producer_tag_i[payload_source*TAG_WIDTH +: TAG_WIDTH],
                        producer_phys_rd_i[payload_source*PHYS_ADDR_WIDTH +: PHYS_ADDR_WIDTH],
                        producer_rd_we_i[payload_source] && !producer_is_store_i[payload_source],
                        producer_is_store_i[payload_source],
                        producer_is_memory_i[payload_source],
                        producer_is_load_i[payload_source],
                        producer_value_i[payload_source*32 +: 32],
                        producer_addr_i[payload_source*32 +: 32]};
                    end
                end
                wire [DATA_WIDTH-1:0] selected_data;
                if(SPLIT_DIRECT_SOURCE!=0 && payload_source==SPLIT_SOURCE_INDEX) begin:g_split_packet
                    localparam integer VALUE_LOW=32+((DIRECT_BRANCH_PAYLOAD!=0)?32:0)+
                        ((DIRECT_STORE_PAYLOAD!=0)?32:0);
                    localparam integer FLAGS=(DIRECT_BRANCH_PAYLOAD!=0)?7:4;
                    wire [DATA_WIDTH-1:0] head_packet={
                        producer_split_head_i[32+PHYS_ADDR_WIDTH +: TAG_WIDTH],
                        producer_split_head_i[32 +: PHYS_ADDR_WIDTH],
                        data[VALUE_LOW+32 +: FLAGS],producer_split_head_i[0 +: 32],data[0 +: VALUE_LOW]};
                    wire [DATA_WIDTH-1:0] saved_packet={
                        producer_split_saved_i[32+PHYS_ADDR_WIDTH +: TAG_WIDTH],
                        producer_split_saved_i[32 +: PHYS_ADDR_WIDTH],
                        data[VALUE_LOW+32 +: FLAGS],producer_split_saved_i[0 +: 32],data[0 +: VALUE_LOW]};
                    assign selected_views=0;
                    rv32_completion_packet_fold #(.WIDTH(DATA_WIDTH)) fold (
                        .head_i(head_packet),.saved_i(saved_packet),.head_choice_i(producer_split_choice_i),
                        .grant_i(selected_mask[payload_lane][payload_source] && !reset_i && !flush_i),
                        .packet_o(selected_data));
`ifndef SYNTHESIS
                    always @(posedge clk_i) if(!reset_i)
                        assert(selected_data===({DATA_WIDTH{selected_mask[payload_lane][payload_source] &&
                            !reset_i && !flush_i}} & data))
                            else $fatal(1,"Fold changed complete original direct CDB payload/default zero");
`endif
                end else begin:g_original_packet
                    rv32_frequency_control_tree #(.LEAVES(WORDS)) select_tree (
                        .signal_i(selected_mask[payload_lane][payload_source] && !reset_i && !flush_i),
                        .views_o(selected_views));
                    for(payload_word=0;payload_word<WORDS;payload_word=payload_word+1) begin:g_word
                        localparam integer LOW=payload_word*16;
                        localparam integer BITS=DATA_WIDTH-LOW>=16?16:DATA_WIDTH-LOW;
                        assign selected_data[LOW +: BITS]={BITS{selected_views[payload_word]}} & data[LOW +: BITS];
                    end
                end
                if(DIRECT_BRANCH_PAYLOAD!=0) begin:g_selected_branch_1
                    if(DIRECT_STORE_PAYLOAD!=0) begin:g_selected_store_1
                        assign {meta_tree[RANK_LEAVES+payload_source],value_tree[RANK_LEAVES+payload_source],memory_tree[RANK_LEAVES+payload_source],target_tree[RANK_LEAVES+payload_source]}=selected_data;
                    end
                    else begin:g_selected_store_0
                        assign {meta_tree[RANK_LEAVES+payload_source],value_tree[RANK_LEAVES+payload_source],memory_tree[RANK_LEAVES+payload_source][63:32],target_tree[RANK_LEAVES+payload_source]}=selected_data;
                        assign memory_tree[RANK_LEAVES+payload_source][31:0]=0;
                    end
                end
                else begin:g_selected_branch_0
                    wire [TAG_WIDTH-1:0] selected_tag;
                    wire [PHYS_ADDR_WIDTH-1:0] selected_phys;
                    wire selected_rd_we,selected_store,selected_memory,selected_load;
                    assign meta_tree[RANK_LEAVES+payload_source]={selected_tag,selected_phys,selected_rd_we,selected_store,3'b0,selected_memory,selected_load};
                    assign target_tree[RANK_LEAVES+payload_source]=0;
                    if(DIRECT_STORE_PAYLOAD!=0) begin:g_selected_store_1
                        assign {selected_tag,selected_phys,selected_rd_we,selected_store,selected_memory,selected_load,value_tree[RANK_LEAVES+payload_source],memory_tree[RANK_LEAVES+payload_source]}=selected_data;
                    end
                    else begin:g_selected_store_0
                        assign {selected_tag,selected_phys,selected_rd_we,selected_store,selected_memory,selected_load,value_tree[RANK_LEAVES+payload_source],memory_tree[RANK_LEAVES+payload_source][63:32]}=selected_data;
                        assign memory_tree[RANK_LEAVES+payload_source][31:0]=0;
                    end
                end
            end else begin:g_zero
                assign meta_tree[RANK_LEAVES+payload_source]=0;
                assign value_tree[RANK_LEAVES+payload_source]=0;
                assign memory_tree[RANK_LEAVES+payload_source]=0;
                assign target_tree[RANK_LEAVES+payload_source]=0;
            end
        end
        for(payload_node=1;payload_node<RANK_LEAVES;payload_node=payload_node+1) begin:g_or
            assign meta_tree[payload_node]=meta_tree[2*payload_node]|meta_tree[2*payload_node+1];
            assign value_tree[payload_node]=value_tree[2*payload_node]|value_tree[2*payload_node+1];
            assign memory_tree[payload_node]=memory_tree[2*payload_node]|memory_tree[2*payload_node+1];
            assign target_tree[payload_node]=target_tree[2*payload_node]|target_tree[2*payload_node+1];
        end
        assign direct_meta[payload_lane]=meta_tree[1];
        assign direct_value[payload_lane]=value_tree[1];
        assign direct_memory[payload_lane]=memory_tree[1];
        assign direct_target[payload_lane]=target_tree[1];
    end endgenerate

    always @(posedge clk_i) begin
        if (reset_i || flush_i) begin
            direct_rr_reg <= 0;
            direct_hold_valid <= 0;
            for (direct_state_lane = 0; direct_state_lane < CDB_WIDTH;
                 direct_state_lane = direct_state_lane + 1) begin
                direct_hold_source[direct_state_lane] <= 0;
                direct_hold_tag[direct_state_lane] <= 0;
            end
        end else begin
            direct_rr_reg <= direct_rr_next;
            for (direct_state_lane = 0; direct_state_lane < CDB_WIDTH;
                 direct_state_lane = direct_state_lane + 1) begin
                direct_hold_valid[direct_state_lane] <=
                    direct_selected_valid[direct_state_lane] && !cdb_ready_i[direct_state_lane];
                if (direct_selected_valid[direct_state_lane] && !cdb_ready_i[direct_state_lane]) begin
                    direct_hold_source[direct_state_lane] <= direct_selected_source[direct_state_lane];
                    direct_hold_tag[direct_state_lane] <=
                        direct_meta[direct_state_lane][PHYS_ADDR_WIDTH+7 +: TAG_WIDTH];
                end
            end
        end
    end

    always @* begin
        // Each lane handshakes independently. Drain stale results even
        // when every lane holding a live result is blocked.
        producer_ready_o = {SOURCES{1'b0}};
        cdb_valid_o = {BE_WIDTH{1'b0}};
        cdb_tag_o = 0; cdb_phys_rd_o = 0; cdb_value_o = 0;
        cdb_addr_o = 0; cdb_branch_target_o = 0; cdb_store_data_o = 0;
        cdb_rd_we_o = 0; cdb_is_store_o = 0; cdb_is_branch_o = 0;
        cdb_branch_taken_o = 0; cdb_redirect_valid_o = 0;
        cdb_is_memory_o = 0; cdb_is_load_o = 0;
        for (source = 0; source < SOURCES; source = source + 1)
            if (producer_valid_i[source] && !direct_eligible[source])
                producer_ready_o[source] = !reset_i && !flush_i;
        for(lane=0;lane<CDB_WIDTH;lane=lane+1) begin
            cdb_valid_o[lane]=!reset_i && !flush_i && direct_selected_valid[lane];
            {cdb_tag_o[lane*TAG_WIDTH +: TAG_WIDTH],
             cdb_phys_rd_o[lane*PHYS_ADDR_WIDTH +: PHYS_ADDR_WIDTH],
             cdb_rd_we_o[lane],cdb_is_store_o[lane],cdb_is_branch_o[lane],
             cdb_branch_taken_o[lane],cdb_redirect_valid_o[lane],
             cdb_is_memory_o[lane],cdb_is_load_o[lane]}=direct_meta[lane];
            cdb_value_o[lane*32 +: 32]=direct_value[lane];
            {cdb_addr_o[lane*32 +: 32],cdb_store_data_o[lane*32 +: 32]}=direct_memory[lane];
            cdb_branch_target_o[lane*32 +: 32]=direct_target[lane];
            for(source=0;source<SOURCES;source=source+1)
                if(!reset_i && !flush_i && selected_mask[lane][source])
                    producer_ready_o[source]=cdb_ready_i[lane];
        end
    end

    assign prf_write_valid_o = cdb_valid_o & cdb_rd_we_o;
    assign prf_write_tag_o = cdb_tag_o;
    assign prf_write_phys_rd_o = cdb_phys_rd_o;
    assign prf_write_value_o = cdb_value_o;
    assign rob_ready_valid_o = cdb_valid_o;
    assign rob_ready_tag_o = cdb_tag_o;
    assign rob_ready_value_o = cdb_value_o;
    assign wakeup_valid_o = cdb_valid_o & cdb_rd_we_o;
    assign wakeup_tag_o = cdb_tag_o;
    assign wakeup_value_o = cdb_value_o;

    initial begin
        if (SOURCES < 1) begin
            $display("ERROR: SOURCES must be positive");
            $finish;
        end
        if (CDB_WIDTH < 1 || CDB_WIDTH > BE_WIDTH) begin
            $display("ERROR: CDB_WIDTH must be in 1..BE_WIDTH");
            $finish;
        end
    end
endmodule
