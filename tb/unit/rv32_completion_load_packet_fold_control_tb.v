`timescale 1ns/1ps
`include "rv32im_defs.vh"
module rv32_completion_load_packet_fold_control_fixture #(parameter integer DIRECT=0,ISSUE_STAGE=0)(output reg done=0);
    localparam integer BW=2,TW=16;
    reg clk=0,reset=1,flush=0;always #5 clk=~clk;
    reg [1:0] trace_valid=0;
    reg [63:0] pc=0,imm=0;
    reg [11:0] op=0;
    reg [9:0] rd=0;
    reg [1:0] rdwe=0,isload=0,isbranch=0;
    reg [9:0] source1=0,source2=0;
    reg [1:0] used1=0,used2=0;
    wire [1:0] ready[0:1],commit_valid[0:1],commit_rdwe[0:1];
    wire [63:0] commit_pc[0:1],commit_value[0:1];
    wire [31:0] commit_tag[0:1];
    wire [1:0] req_valid,req_load,resp_ready,redirect,halted,error;
    wire [31:0] req_addr[0:1],redirect_pc[0:1];
    wire [15:0] req_tag[0:1];
    reg commit_ready=0,resp_valid=0,resp_error=0,ack_valid=0;
    reg [15:0] held_store_tag=0;
    reg [3:0] mem_size=4'b1010;
    wire [1:0] isstore={(op[6 +: 6]==`RV32IM_OP_SW || op[6 +: 6]==`RV32IM_OP_SH || op[6 +: 6]==`RV32IM_OP_SB),
                      (op[0 +: 6]==`RV32IM_OP_SW || op[0 +: 6]==`RV32IM_OP_SH || op[0 +: 6]==`RV32IM_OP_SB)};
    wire [15:0] req_mask[0:1];
    wire [127:0] req_data[0:1];
    integer stores_seen=0,state_samples=0,mdu_samples=0,load_branch_wakes=0;
    reg [15:0] held_load_tag=0;
    reg held_load_seen=0;
    integer read_count=0,received=0,expected=0,timeout_count,i,lane;
    integer count_delta_edges=0;
    reg [2:0] count_delta_seen=0;
    integer captures=0,previews=0,applies=0,pending_edges=0;
    integer window_checks=0,window_head_checks=0,window_older_checks=0;
    reg [15:0] first_branch_tag=0;
    reg [31:0] expected_pc[0:31],expected_value[0:31];
    reg expected_we[0:31];
    genvar policy;
    generate for(policy=0;policy<2;policy=policy+1) begin:g_backend
        rv32_backend_joint #(.BE_WIDTH(BW),.ROB_ENTRIES(8),.PHYS_REGS(40),
            .RS_ENTRIES(8),.LSQ_ENTRIES(4),.TAG_WIDTH(TW),.CDB_WIDTH(2),.INT_ISSUE_WIDTH(2),
            .RS_ISSUE_METADATA(1),.RS_ARITHMETIC_PRECOMPUTE(1),.RS_COMPARISON_PRECOMPUTE(1),.RS_PC_PRECOMPUTE(1),.ALU_PRED_TARGET_CLASS_COMPARE(1),.ISSUE_PIPELINE(ISSUE_STAGE),.PRF_VALUE_SRAM(1),.PRF_READ_MUX_IMPL(1),.CHECKPOINT_IMPL(1),.RAT_RECOVERY_IMPL(1),
            .LOCAL_EXEC_RECOVERY(1),.RECOVERY_DIRECT_APPLY(DIRECT),.RECOVERY_ROB_CREDIT(1),
            .ROB_RECOVERY_PENDING_OWNER(1),.ROB_RECOVERY_WINDOW_OWNER(1),.MDU_OWNED_STEP(1),.LSQ_QUALIFIED_ADDRESS_WRITE(1),.RS_OCCUPANCY_DELTA_SELECT(1),.MDU_QUALIFIED_ISSUE_CLASS(1),.LSQ_INVALID_PAYLOAD_PRELOAD(1),.LSQ_QUALIFIED_METADATA_WRITE(0),.LSQ_REPORT_RANGE_CARRY_SELECT(1),.RS_MDU_CLASS_PRESELECT(!ISSUE_STAGE),.LSQ_REPORT_PREFIX_IDENTITY_QUERY(0),.LSQ_REPORT_PACKET_PREFIX_SELECT(1),.COMPLETION_LOAD_PACKET_FOLD(policy),.RS_ALLOC_STATIC_WRITE(1),.DISPATCH_PIPELINE(1),.LSQ_ALLOC_SLOT_PRESELECT(1),.LSQ_ALLOC_PAYLOAD_PRESELECT(1),.LSQ_PHASED_DATA_OWNER(1),.LSQ_PHASED_DIRECT_WRITE_EVENTS(1),.LSQ_PHASED_ALLOC_EXCLUSIVE(1),.BRANCH_CAPTURE_REDIRECT_READY(1),.BRANCH_CAPTURE_PHASE_VALID(1),.BRANCH_CAPTURE_RESULT_OWNER(1),.EARLY_FRONT_REDIRECT(1),.ROB_COMPLETION_COMMIT_BYPASS(1),
            .COMPLETION_SOURCE_STATE_QUERY(2),
            .LSQ_ROB_QUERY_PREDECODE(1),.LSQ_RESPONSE_QUERY_PREDECODE(1),.LSQ_RESPONSE_SOURCE_QUERY(1),.LOAD_COMPLETION_BYPASS(2),.LOAD_WAKE_BYPASS(1),.LSQ_SAVED_REPORT_PRIORITY(1),
            .LSQ_HEAD_LOAD_IDENTITY_QUERY(1),.LSQ_HELD_LOAD_IDENTITY_QUERY(0),.LSQ_REPORT_RECOVERY_PREQUALIFY(1),.LSQ_REPORT_RECOVERY_CIRCULAR_COMPARE(1),
            .LSQ_HEAD_STORE_ACK_BYPASS(1),.LSQ_STORE_ACK_SOURCE_QUERY(1),.LSQ_HEAD_LOAD_PACKET_PRESELECT(1)) dut (
            .clk_i(clk),.reset_i(reset),.flush_i(flush),
            .trace_valid_i(trace_valid),.trace_ready_o(ready[policy]),.trace_pc_i(pc),
            .trace_inst_i(64'b0),.trace_op_i(op),.trace_imm_i(imm),.trace_rd_i(rd),
            .trace_rs1_i(source1),.trace_rs2_i(source2),.trace_rd_we_i(rdwe),
            .trace_rs1_used_i(isbranch|isstore|used1),.trace_rs2_used_i(isbranch|isstore|used2),
            .trace_is_load_i(isload),.trace_is_store_i(isstore),.trace_is_branch_i(isbranch),
            .trace_is_halt_i(2'b0),.trace_is_error_i(2'b0),.trace_mem_size_i(mem_size),
            .trace_mem_unsigned_i(2'b0),.trace_store_data_i(256'b0),
            .trace_pred_taken_i(2'b0),.trace_pred_target_i(64'b0),
            .trace_pred_kind_i(4'b0101),.trace_pred_metadata_i(32'b0),
            .dcache_req_valid_o(req_valid[policy]),.dcache_req_ready_i(1'b1),
            .dcache_req_is_load_o(req_load[policy]),.dcache_req_addr_o(req_addr[policy]),
            .dcache_req_lsq_tag_o(req_tag[policy]),.dcache_req_mask_o(req_mask[policy]),.dcache_req_wdata_o(req_data[policy]),
            .dcache_resp_valid_i(resp_valid),.dcache_resp_ready_o(resp_ready[policy]),
            .dcache_resp_lsq_tag_i(held_load_tag),.dcache_resp_query_valid_i({1'b0,resp_valid}),
            .dcache_resp_query_tags_i({16'b0,held_load_tag}),.dcache_resp_addr_i(32'h20),
            .dcache_resp_line_data_i(128'b0),.dcache_resp_word_data_i(32'h12345678),
            .dcache_resp_line_valid_i(1'b0),.dcache_resp_error_i(resp_error),
            .dcache_store_ack_valid_i(ack_valid),.dcache_store_ack_lsq_tag_i(held_store_tag),
            .dcache_store_ack_error_i(1'b0),.store_ack_query_valid_i({ack_valid,1'b0}),
            .store_ack_query_tag_i({held_store_tag,16'b0}),.commit_ready_i(commit_ready),
            .commit_valid_o(commit_valid[policy]),.commit_pc_o(commit_pc[policy]),
            .commit_rd_we_o(commit_rdwe[policy]),.commit_value_o(commit_value[policy]),
            .commit_tag_o(commit_tag[policy]),.redirect_valid_o(redirect[policy]),
            .redirect_pc_o(redirect_pc[policy]),.halted_o(halted[policy]),.error_o(error[policy]));
    end endgenerate
    always @(posedge clk) if(!reset && !g_backend[0].dut.rs.flush_valid_i) begin
        count_delta_edges=count_delta_edges+1;
        if(g_backend[0].dut.rs.issue_fire_count>=0 && g_backend[0].dut.rs.issue_fire_count<=2)
            count_delta_seen[g_backend[0].dut.rs.issue_fire_count]=1'b1;
    end
    always @(negedge clk) begin
        #2;
        if(!reset) begin
            assert({g_backend[0].dut.lsq_report_identity_tags,g_backend[0].dut.lsq_report_identity_queries,
                    g_backend[0].dut.lsq_report_identity_live,g_backend[0].dut.lsq_report_completion_state,
                    g_backend[0].dut.lsq_report_identity_recovery_kill}===
                   {g_backend[1].dut.lsq_report_identity_tags,g_backend[1].dut.lsq_report_identity_queries,
                    g_backend[1].dut.lsq_report_identity_live,g_backend[1].dut.lsq_report_completion_state,
                    g_backend[1].dut.lsq_report_identity_recovery_kill})
                else $fatal(1,"Prefix query changed a raw full identity/lookup result direct=%0d",DIRECT);
            assert({g_backend[0].dut.lsq.complete_slot_found,g_backend[0].dut.lsq.complete_slot_select,
                    g_backend[0].dut.lsq.prepared_report_payload,g_backend[0].dut.lsq.load_complete_rob_query_o,
                    g_backend[0].dut.lsq.report_hold_valid,g_backend[0].dut.lsq.report_hold_tag}===
                   {g_backend[1].dut.lsq.complete_slot_found,g_backend[1].dut.lsq.complete_slot_select,
                    g_backend[1].dut.lsq.prepared_report_payload,g_backend[1].dut.lsq.load_complete_rob_query_o,
                    g_backend[1].dut.lsq.report_hold_valid,g_backend[1].dut.lsq.report_hold_tag})
                else $fatal(1,"Complete packet prefix changed raw complete payload/slot/full hold identity");
            assert({g_backend[0].dut.cdb_valid,g_backend[0].dut.cdb_tag,g_backend[0].dut.cdb_phys,
                    g_backend[0].dut.cdb_value,g_backend[0].dut.producer_ready_r}===
                   {g_backend[1].dut.cdb_valid,g_backend[1].dut.cdb_tag,g_backend[1].dut.cdb_phys,
                    g_backend[1].dut.cdb_value,g_backend[1].dut.producer_ready_r})
                else $fatal(1,"Candidate fold changed raw direct CDB metadata/value/producer ready");
            assert(g_backend[0].dut.rs.occupancy_o===g_backend[1].dut.rs.occupancy_o)
                else $fatal(1,"RS count delta changed saved occupancy direct=%0d",DIRECT);
            assert({ready[0],commit_valid[0],req_valid[0],resp_ready[0],redirect[0],halted[0],error[0]}==
                   {ready[1],commit_valid[1],req_valid[1],resp_ready[1],redirect[1],halted[1],error[1]})
                else $fatal(1,"RS count / MDU class changed a public handshake/cycle, direct=%0d",DIRECT);
            for(lane=0;lane<BW;lane=lane+1) if(commit_valid[0][lane])
                assert({commit_pc[0][lane*32+:32],commit_value[0][lane*32+:32],commit_rdwe[0][lane],commit_tag[0][lane*TW+:TW]}==
                       {commit_pc[1][lane*32+:32],commit_value[1][lane*32+:32],commit_rdwe[1][lane],commit_tag[1][lane*TW+:TW]})
                    else $fatal(1,"RS count / MDU class changed valid commit packet");
            if(req_valid[0]) assert({req_load[0],req_addr[0],req_tag[0],req_mask[0],req_data[0]}=={req_load[1],req_addr[1],req_tag[1],req_mask[1],req_data[1]});
            if(redirect[0]) assert(redirect_pc[0]==redirect_pc[1]);
            assert({g_backend[0].dut.branch_pending,g_backend[0].dut.rob_head,
                    g_backend[0].dut.rob_tail,g_backend[0].dut.rob_occupancy,g_backend[0].dut.rob_entry_valid,
                    g_backend[0].dut.rob_entry_generation,g_backend[0].dut.free_bitmap_state}==
                   {g_backend[1].dut.branch_pending,g_backend[1].dut.rob_head,
                    g_backend[1].dut.rob_tail,g_backend[1].dut.rob_occupancy,g_backend[1].dut.rob_entry_valid,
                    g_backend[1].dut.rob_entry_generation,g_backend[1].dut.free_bitmap_state})
                else $fatal(1,"RS count / MDU class changed row ownership/allocator state");
        end
    end
    always @(posedge clk) if(!reset) begin
        ack_valid<=req_valid[0] && !req_load[0];
        if(req_valid[0]) begin
            if(req_load[0]) begin
                assert(req_addr[0]==32'h20) else $fatal(1,"Unexpected load request");
                held_load_tag<=req_tag[0];held_load_seen<=1;read_count=read_count+1;
            end else begin
                case(stores_seen)
                    0:assert(req_addr[0]==32'h30 && req_mask[0]==16'h0001);
                    1:assert(req_addr[0]==32'h32 && req_mask[0]==16'h000c);
                    2:assert(req_addr[0]==32'h34 && req_mask[0]==16'h00f0);
                    default:$fatal(1,"Unexpected STORE request");
                endcase
                assert(req_data[0]==0);held_store_tag<=req_tag[0];stores_seen=stores_seen+1;
            end
        end
        for(integer n=0;n<BW;n=n+1)
            if(g_backend[1].dut.lsq_load_complete_valid && g_backend[1].dut.lsq_load_complete_ready &&
               g_backend[1].dut.raw_rs_issue_valid[n] &&
               g_backend[1].dut.raw_rs_issue_op[n*6 +: 6]==`RV32IM_OP_BNE) begin
                assert(g_backend[1].dut.raw_rs_issue_src1[n*32 +: 32]==32'h12345678);
                load_branch_wakes=load_branch_wakes+1;
            end
        if(|g_backend[1].dut.rob_wb_valid) state_samples=state_samples+1;
        if(g_backend[1].dut.completion_source_masks[2] ||
           g_backend[1].dut.completion_source_masks[6]) mdu_samples=mdu_samples+1;
        if(resp_valid && resp_error) begin
            assert(g_backend[0].dut.lsq_load_complete_error &&
                   g_backend[1].dut.lsq_load_complete_error);
            assert(!commit_valid[0][0] || commit_pc[0][0 +: 32]!=32'h1500)
                else $fatal(1,"Error LOAD committed on its response edge");
        end
        if(commit_valid[0][0] && commit_pc[0][0 +: 32]==32'h1500) begin
            assert(g_backend[0].dut.rob.head_ready[0] && g_backend[0].dut.rob.head_error[0] &&
                   g_backend[1].dut.rob.head_ready[0] && g_backend[1].dut.rob.head_error[0])
                else $fatal(1,"Error terminal record lacks registered error state");
        end
        if(g_backend[1].dut.branch_capture_write) begin
            captures=captures+1;
            if(captures==1) first_branch_tag=g_backend[1].dut.branch_capture_next[
                g_backend[1].dut.BRANCH_CAPTURE_WIDTH-1 -: TW];
        end
        if(g_backend[1].dut.rob_recovery_preview) previews=previews+1;
        if(g_backend[1].dut.rob_recovery_accept_source) applies=applies+1;
        if(g_backend[1].dut.branch_pending) begin
            pending_edges=pending_edges+1;
            window_checks=window_checks+1;
            assert(g_backend[0].dut.rob.recovery_found==g_backend[1].dut.rob.recovery_found &&
                   g_backend[0].dut.rob.chosen_age==g_backend[1].dut.rob.chosen_age &&
                   g_backend[0].dut.rob.chosen_slot==g_backend[1].dut.rob.chosen_slot &&
                   g_backend[0].dut.rob.recovery_preview_kill==g_backend[1].dut.rob.recovery_preview_kill)
                else $fatal(1,"Window ownership changed recovery selection or kill data");
            if(g_backend[1].dut.rob.chosen_age==0) window_head_checks=window_head_checks+1;
            else window_older_checks=window_older_checks+1;
        end
        if(commit_ready) for(integer c=0;c<BW;c=c+1) if(commit_valid[0][c]) begin
            if(received>=expected || commit_pc[0][c*32+:32]!==expected_pc[received] ||
                    commit_rdwe[0][c]!==expected_we[received] ||
                    (expected_we[received] && commit_value[0][c*32+:32]!==expected_value[received]))
                $fatal(1,"Unexpected committed packet direct=%0d index=%0d pc=%h value=%h",DIRECT,
                    received,commit_pc[0][c*32+:32],commit_value[0][c*32+:32]);
            received=received+1;
        end
    end
    task tick;begin @(posedge clk);#1;end endtask
    task expect_packet(input [31:0] p,input [31:0] v,input bit we);
        begin expected_pc[expected]=p;expected_value[expected]=v;expected_we[expected]=we;expected=expected+1;end
    endtask
    task send(input [1:0] valid,input [63:0] p,input [11:0] o,input [63:0] displacement,
            input [9:0] dest,input [1:0] we,input [1:0] load,input [1:0] branch);
        begin
            @(negedge clk);trace_valid=valid;pc=p;op=o;imm=displacement;rd=dest;
            rdwe=we;isload=load;isbranch=branch;#1;
            for(timeout_count=0;timeout_count<60 && ((ready[0]&valid)!=valid);timeout_count=timeout_count+1) begin
                if((ready[0]&valid)!=0) $fatal(1,"Sample requires atomic admission of its tiny bundle");
                tick;@(negedge clk);#1;
            end
            if((ready[0]&valid)!=valid) $fatal(1,"Trace admission timeout");
            tick;@(negedge clk);trace_valid=0;
        end
    endtask
    task wait_commits;
        begin
            for(timeout_count=0;timeout_count<100 && received!=expected;timeout_count=timeout_count+1) tick;
            if(received!=expected) $fatal(1,"Commit sample did not drain");
            @(negedge clk);
        end
    endtask
    task wait_pending;
        begin
            for(timeout_count=0;timeout_count<40 && !g_backend[1].dut.branch_pending;timeout_count=timeout_count+1) tick;
            if(!g_backend[1].dut.branch_pending) $fatal(1,"Branch did not capture a pending owner");
        end
    endtask
    initial begin
        tick;tick;@(negedge clk);reset=0;
        expect_packet(32'h1000,32'h12345678,1);expect_packet(32'h1004,3,1);
        expect_packet(32'h1008,0,0);expect_packet(32'h1048,7,1);
        send(1,64'h1000,{6'b0,`RV32IM_OP_LW},64'h20,10'd1,1,1,0);
        send(1,64'h1004,{6'b0,`RV32IM_OP_ADDI},64'd3,10'd2,1,0,0);
        // Both instructions acquire ROB identities together; the younger ADDI
        // may execute but recovery must remove it before architectural commit.
        source1={5'd0,5'd1};
        send(3,{32'h100c,32'h1008},{`RV32IM_OP_ADDI,`RV32IM_OP_BNE},
            {32'hbad,32'h40},{5'd3,5'd0},2'b10,0,2'b01);
        source1=0;
        // A real renamed LOAD wake makes the dependent BNE ready.
        for(timeout_count=0;timeout_count<30 && !held_load_seen;timeout_count=timeout_count+1) tick;
        if(!held_load_seen || read_count!=1) $fatal(1,"Older delayed load was not retained exactly once");
        @(negedge clk);resp_valid=1;tick;@(negedge clk);resp_valid=0;
        wait_pending;
        // Presents actual new work across apply, including optional direct
        // recovery allocation credits; staged mode preserves its hold.
        send(1,64'h1048,{6'b0,`RV32IM_OP_ADDI},64'd7,10'd3,1,0,0);
        commit_ready=1;
        wait_commits;
        if(captures!=1 || applies!=1 || previews==0 || pending_edges<(DIRECT?1:2))
            $fatal(1,"Recovery lifecycle was not exercised");
        // Five retained arithmetic points, using real renamed operands. The ADD
        // follows its two-lane producer bundle without waiting for commit.
        expect_packet(32'h1080,32'hffffffff,1);expect_packet(32'h1084,1,1);
        send(3,{32'h1084,32'h1080},{`RV32IM_OP_ADDI,`RV32IM_OP_ADDI},
            {32'd1,32'hffffffff},{5'd7,5'd6},3,0,0);
        source1={5'd0,5'd6};source2={5'd0,5'd7};used1=1;used2=1;
        expect_packet(32'h1088,0,1);
        send(1,64'h1088,{6'b0,`RV32IM_OP_ADD},0,10'd8,1,0,0);
        source1={5'd0,5'd7};source2={5'd0,5'd6};
        expect_packet(32'h108c,2,1);
        send(1,64'h108c,{6'b0,`RV32IM_OP_SUB},0,10'd9,1,0,0);
        source1={5'd0,5'd6};source2=0;used2=0;
        expect_packet(32'h1090,32'hfffffffe,1);
        send(1,64'h1090,{6'b0,`RV32IM_OP_ADDI},64'hffffffff,10'd10,1,0,0);
        source1=0;source2=0;used1=0;used2=0;
        wait_commits;
        // Four real compare results: signed/unsigned disagreement and a
        // sign-extended immediate. Compare both lanes and original commit data.
        source1={5'd6,5'd6};source2={5'd7,5'd7};used1=3;used2=3;
        expect_packet(32'h10a0,1,1);expect_packet(32'h10a4,0,1);
        send(3,{32'h10a4,32'h10a0},{`RV32IM_OP_SLTU,`RV32IM_OP_SLT},0,{5'd12,5'd11},3,0,0);
        source1={5'd7,5'd6};source2=0;used2=0;
        expect_packet(32'h10a8,1,1);expect_packet(32'h10ac,1,1);
        send(3,{32'h10ac,32'h10a8},{`RV32IM_OP_SLTIU,`RV32IM_OP_SLTI},{32'hffffffff,32'b0},{5'd14,5'd13},3,0,0);
        wait_commits;source1=0;source2=0;used1=0;used2=0;
        // Two real AUIPC results and a JAL link exercise row-local PC math,
        // full-width wrap, negative immediate and unchanged branch capture.
        expect_packet(32'hfffffffc,4,1);expect_packet(32'h10b4,32'h10b3,1);
        send(3,{32'h10b4,32'hfffffffc},{`RV32IM_OP_AUIPC,`RV32IM_OP_AUIPC},
            {32'hffffffff,32'd8},{5'd16,5'd15},3,0,0);
        wait_commits;
        expect_packet(32'h10b8,32'h10bc,1);
        send(1,64'h10b8,{6'b0,`RV32IM_OP_JAL},64'h40,10'd17,1,0,1);
        wait_commits;
        // Wrap and reuse all eight ROB rows with the original complete tags.
        for(i=0;i<8;i=i+1) begin
            expect_packet(32'h1100+i*4,(i==3)?32'b0:32'(10+i),1);
            send(1,64'(32'h1100+i*4),{6'b0,(i==3)?`RV32IM_OP_MUL:`RV32IM_OP_ADDI},64'(10+i),10'd4,1,0,0);
        end
        wait_commits;
        if(g_backend[1].dut.rob_entry_generation[first_branch_tag[5:3]*10+:10]==first_branch_tag[6+:10])
            $fatal(1,"Recovery row generation reuse was not exercised");
        // Whole flush while the certificate is held clears the private owner.
        @(negedge clk);reset=1;commit_ready=0;tick;@(negedge clk);reset=0;
        send(1,64'h1200,{6'b0,`RV32IM_OP_BEQ},64'h40,0,0,0,1);wait_pending;
        @(negedge clk);flush=1;tick;@(negedge clk);flush=0;tick;
        if(g_backend[1].dut.branch_pending || g_backend[1].dut.recovery_descriptor_valid)
            $fatal(1,"Whole flush retained a pending recovery owner");
        @(negedge clk);reset=1;tick;@(negedge clk);reset=0;
        send(1,64'h1300,{6'b0,`RV32IM_OP_BEQ},64'h40,0,0,0,1);wait_pending;
        @(negedge clk);reset=1;tick;@(negedge clk);reset=0;tick;
        if(g_backend[1].dut.branch_pending || g_backend[1].dut.recovery_descriptor_valid)
            $fatal(1,"Reset retained a pending recovery owner");
        // Reacquire a real nonzero base after reset. Three STORE addresses
        // exercise full-width wrapping arithmetic and the unchanged LSQ packet.
        commit_ready=1;expect_packet(32'h13f0,32'hffffffff,1);
        send(1,64'h13f0,{6'b0,`RV32IM_OP_ADDI},64'hffffffff,10'd6,1,0,0);
        wait_commits;source1={5'd0,5'd6};
        // Three access sizes reach ordinary completion and buffered STORE
        // admission, with real ACKs; compare the exact public masks/words.
        commit_ready=1;
        expect_packet(32'h1400,0,0);mem_size=4'b1000;
        send(1,64'h1400,{6'b0,`RV32IM_OP_SB},64'h31,0,0,0,0);wait_commits;
        expect_packet(32'h1404,0,0);mem_size=4'b1001;
        send(1,64'h1404,{6'b0,`RV32IM_OP_SH},64'h33,0,0,0,0);wait_commits;
        expect_packet(32'h1408,0,0);mem_size=4'b1010;
        send(1,64'h1408,{6'b0,`RV32IM_OP_SW},64'h35,0,0,0,0);wait_commits;
        for(timeout_count=0;timeout_count<30 && stores_seen!=3;timeout_count=timeout_count+1) tick;
        if(stores_seen!=3) $fatal(1,"STORE size sample did not drain");
        repeat(3) tick;
        source1=0;source2=0;
        // An error on the head-return edge must retain the original precise
        // error and block same-edge commit, then emit the original registered
        // terminal commit record before error_o; no fabricated table data.
        expect_packet(32'h1500,32'h12345678,1);
        send(1,64'h1500,{6'b0,`RV32IM_OP_LW},64'h20,10'd5,1,1,0);
        for(timeout_count=0;timeout_count<30 && read_count!=2;timeout_count=timeout_count+1) tick;
        if(read_count!=2) $fatal(1,"Error LOAD request absent");
        @(negedge clk);resp_valid=1;resp_error=1;tick;@(negedge clk);resp_valid=0;
        for(timeout_count=0;timeout_count<30 && !error[0];timeout_count=timeout_count+1) tick;
        if(error!=2'b11 || state_samples<12 || received!=expected || mdu_samples==0 || load_branch_wakes==0) $fatal(1,"Precise error/state selection not exercised");
        // Reset cancels its pending owner before the !reset monitor edge.
        // Three sampled owners cover normal BNE, JAL and whole-flush cases.
        $display("Window sample direct=%0d checks=%0d at_head=%0d retained_older=%0d",
                 DIRECT,window_checks,window_head_checks,window_older_checks);
        if(window_checks<3 || window_head_checks==0 || window_older_checks==0)
            $fatal(1,"Pending recovery did not cover head and older-retained window positions");
        done=1;
        if(count_delta_seen!=3'b111 || count_delta_edges<10)
            $fatal(1,"Missing real normal count0/1/2 coverage seen=%b edges=%0d",count_delta_seen,count_delta_edges);
        $display("COUNTS: direct=%0d count0/1/2=%b edges=%0d",DIRECT,count_delta_seen,count_delta_edges);
        $display("PASS: invalid LSQ private preload shared backend direct=%0d captures=%0d previews=%0d source_accepts=%0d load_branch_wakes=%0d",DIRECT,captures,previews,applies,load_branch_wakes);
    end
    always @(posedge clk) begin
        #1;
        for(integer row=0;row<4;row=row+1) begin
            assert(g_backend[0].dut.lsq.valid_mem[row]===g_backend[1].dut.lsq.valid_mem[row]) else $fatal(1,"Metadata owner changed valid state");
            assert(g_backend[0].dut.lsq.load_mem[row]===g_backend[1].dut.lsq.load_mem[row]) else $fatal(1,"Metadata owner changed load state");
            assert(g_backend[0].dut.lsq.store_mem[row]===g_backend[1].dut.lsq.store_mem[row]) else $fatal(1,"Metadata owner changed store state");
            assert(g_backend[0].dut.lsq.retired_mem[row]===g_backend[1].dut.lsq.retired_mem[row]) else $fatal(1,"Metadata owner changed retired state");
            assert(g_backend[0].dut.lsq.generation_mem[row]===g_backend[1].dut.lsq.generation_mem[row]) else $fatal(1,"Metadata owner changed generation state");
            assert(g_backend[0].dut.lsq.generation_next_mem[row]===g_backend[1].dut.lsq.generation_next_mem[row]) else $fatal(1,"Metadata owner changed generation_next state");
            assert(g_backend[0].dut.lsq.size_mem[row]===g_backend[1].dut.lsq.size_mem[row]) else $fatal(1,"Metadata owner changed size state");
            assert(g_backend[0].dut.lsq.unsigned_mem[row]===g_backend[1].dut.lsq.unsigned_mem[row]) else $fatal(1,"Metadata owner changed unsigned state");
            assert(g_backend[0].dut.lsq.addr_ready_mem[row]===g_backend[1].dut.lsq.addr_ready_mem[row]) else $fatal(1,"Metadata owner changed addr_ready state");
            assert(g_backend[0].dut.lsq.data_ready_mem[row]===g_backend[1].dut.lsq.data_ready_mem[row]) else $fatal(1,"Metadata owner changed data_ready state");
            assert(g_backend[0].dut.lsq.mask_mem[row]===g_backend[1].dut.lsq.mask_mem[row]) else $fatal(1,"Metadata owner changed mask state");
            assert(g_backend[0].dut.lsq.request_sent_mem[row]===g_backend[1].dut.lsq.request_sent_mem[row]) else $fatal(1,"Metadata owner changed request_sent state");
            assert(g_backend[0].dut.lsq.response_wait_mem[row]===g_backend[1].dut.lsq.response_wait_mem[row]) else $fatal(1,"Metadata owner changed response_wait state");
            assert(g_backend[0].dut.lsq.complete_mem[row]===g_backend[1].dut.lsq.complete_mem[row]) else $fatal(1,"Metadata owner changed complete state");
            assert(g_backend[0].dut.lsq.load_reported_mem[row]===g_backend[1].dut.lsq.load_reported_mem[row]) else $fatal(1,"Metadata owner changed load_reported state");
            assert(g_backend[0].dut.lsq.complete_error_mem[row]===g_backend[1].dut.lsq.complete_error_mem[row]) else $fatal(1,"Metadata owner changed complete_error state");
            assert(g_backend[0].dut.lsq.forward_mask_mem[row]===g_backend[1].dut.lsq.forward_mask_mem[row]) else $fatal(1,"Metadata owner changed forward_mask state");
            assert(g_backend[0].dut.lsq.store_commit_mem[row]===g_backend[1].dut.lsq.store_commit_mem[row]) else $fatal(1,"Metadata owner changed store_commit state");
            assert(g_backend[0].dut.lsq.store_ack_mem[row]===g_backend[1].dut.lsq.store_ack_mem[row]) else $fatal(1,"Metadata owner changed store_ack state");
            assert(g_backend[0].dut.lsq.store_ack_error_mem[row]===g_backend[1].dut.lsq.store_ack_error_mem[row]) else $fatal(1,"Metadata owner changed store_ack_error state");
        end
    end
endmodule
module rv32_completion_load_packet_fold_control_tb;
    wire staged_done,direct_done;
    rv32_completion_load_packet_fold_control_fixture #(.DIRECT(0),.ISSUE_STAGE(1)) staged (.done(staged_done));
    rv32_completion_load_packet_fold_control_fixture #(.DIRECT(1)) direct (.done(direct_done));
    wire range_done;
    rv32_completion_load_packet_fold_probe range_sample (.done(range_done));
    initial begin wait(staged_done && direct_done && range_done);#4;$display("PASS: limited paired complete CDB LOAD packet fold control sample");$finish;end
    initial begin #6000;$fatal(1,"Pending owner sample timeout");end
endmodule

module rv32_completion_load_packet_fold_probe(output reg done=0);
    localparam integer TW=16,PW=6,S=4,BW=2;
    reg clk=0,reset=1,flush=0;always #5 clk=~clk;
    reg [3:0] valid=0;
    reg [1:0] ready=0;
    reg choice=1,live_valid=0;
    reg [15:0] live_tag=0;
    reg [15:0] head_tag=16'h8009,saved_tag=16'h0009;
    wire [53:0] head_packet={head_tag,6'h25,32'h8001ff80};
    wire [53:0] saved_packet={saved_tag,6'h13,32'h1234abcd};
    wire [15:0] selected_tag=choice?head_tag:saved_tag;
    wire [5:0] selected_phys=choice?6'h25:6'h13;
    wire [31:0] selected_value=choice?32'h8001ff80:32'h1234abcd;
    wire [63:0] tags={selected_tag,16'h0031,16'h0021,16'h0011};
    wire [23:0] phys={selected_phys,6'd3,6'd2,6'd1};
    wire [127:0] values={selected_value,32'h8abcdef0,32'hffffffff,32'h76543210};
    wire [3:0] producer_ready[0:1];
    wire [1:0] cvalid[0:1],rdwe[0:1],store[0:1],branch[0:1],taken[0:1],redirect[0:1],memory[0:1],load[0:1];
    wire [31:0] ctags[0:1];
    wire [11:0] cphys[0:1];
    wire [63:0] cvalues[0:1],caddr[0:1],cstoredata[0:1],ctarget[0:1];
    wire [7:0] masks[0:1];
    integer edges=0,blocked_edges=0,high_tag_holds=0,filtered_edges=0;
    genvar policy;
    generate for(policy=0;policy<2;policy=policy+1) begin:g_network
        rv32_completion_network #(.BE_WIDTH(BW),.CDB_WIDTH(2),.SOURCES(S),
            .TAG_WIDTH(TW),.PHYS_ADDR_WIDTH(PW),
            .DIRECT_BRANCH_PAYLOAD(1),.DIRECT_STORE_PAYLOAD(1),
            .SPLIT_DIRECT_SOURCE(policy),.SPLIT_SOURCE_INDEX(3)) dut (
            .clk_i(clk),.reset_i(reset),.flush_i(flush),
            .producer_valid_i(valid),.producer_ready_o(producer_ready[policy]),
            .producer_split_head_i(head_packet),.producer_split_saved_i(saved_packet),.producer_split_choice_i(choice),
            .producer_tag_i(tags),.producer_phys_rd_i(phys),.producer_value_i(values),
            .producer_addr_i(128'h81234567_89abcdef_01234567_76543210),
            .producer_branch_target_i(128'hffffffff_80000000_00000001_abcdef00),
            .producer_store_data_i(128'h55aa00ff_aa55ff00_80000001_12345678),
            .producer_rd_we_i(4'b1111),.producer_is_store_i(4'b0010),
            .producer_is_branch_i(4'b0100),.producer_branch_taken_i(4'b0100),
            .producer_redirect_valid_i(4'b0100),.producer_is_memory_i(4'b1010),.producer_is_load_i(4'b1000),
            .producer_target_live_i(4'b1111),.live_tag_valid_i(live_valid),.live_tag_i(live_tag),
            .cdb_valid_o(cvalid[policy]),.cdb_ready_i(ready),.cdb_tag_o(ctags[policy]),
            .cdb_phys_rd_o(cphys[policy]),.cdb_value_o(cvalues[policy]),.cdb_addr_o(caddr[policy]),
            .cdb_branch_target_o(ctarget[policy]),.cdb_store_data_o(cstoredata[policy]),
            .cdb_rd_we_o(rdwe[policy]),.cdb_is_store_o(store[policy]),.cdb_is_branch_o(branch[policy]),
            .cdb_branch_taken_o(taken[policy]),.cdb_redirect_valid_o(redirect[policy]),
            .cdb_is_memory_o(memory[policy]),.cdb_is_load_o(load[policy]),.direct_source_mask_o(masks[policy]));
    end endgenerate
    task tick;begin @(posedge clk);#2;end endtask
    always @(negedge clk) begin
        #2;
        assert({producer_ready[0],cvalid[0],ctags[0],cphys[0],cvalues[0],caddr[0],cstoredata[0],ctarget[0],
                rdwe[0],store[0],branch[0],taken[0],redirect[0],memory[0],load[0],masks[0]}===
               {producer_ready[1],cvalid[1],ctags[1],cphys[1],cvalues[1],caddr[1],cstoredata[1],ctarget[1],
                rdwe[1],store[1],branch[1],taken[1],redirect[1],memory[1],load[1],masks[1]})
            else $fatal(1,"Full CDB candidate fold changed raw protocol/payload/optional fields");
    end
    always @(posedge clk) begin
        #1;
        assert({g_network[0].dut.direct_rr_reg,g_network[0].dut.direct_hold_valid}===
               {g_network[1].dut.direct_rr_reg,g_network[1].dut.direct_hold_valid})
            else $fatal(1,"Candidate fold changed direct RR/held state");
        for(integer lane=0;lane<2;lane=lane+1) begin
            assert({g_network[0].dut.direct_hold_source[lane],g_network[0].dut.direct_hold_tag[lane]}===
                   {g_network[1].dut.direct_hold_source[lane],g_network[1].dut.direct_hold_tag[lane]})
                else $fatal(1,"Candidate fold changed full held source/tag including invalid payload state");
            if(!reset && g_network[0].dut.direct_hold_valid[lane]) begin
                blocked_edges=blocked_edges+1;
                if(g_network[0].dut.direct_hold_tag[lane]==16'h8009) high_tag_holds=high_tag_holds+1;
            end
        end
        if(!reset) begin edges=edges+1;if(live_valid) filtered_edges=filtered_edges+1;end
    end
    initial begin
        repeat(2) tick;
        @(negedge clk);reset=0;valid=4'b1001;ready=0;tick;
        tick;
        // Drop a stale full high-generation tag using the original live filter.
        // The rejected producer is actually ready/drained before a new offer.
        @(negedge clk);live_valid=1;live_tag=16'h0009;tick;
        assert(producer_ready[0]==4'b1001 && cvalid[0]==0);
        @(negedge clk);live_valid=0;choice=0;valid=4'b1111;ready=2'b01;tick;
        @(negedge clk);ready=0;tick;
        @(negedge clk);ready=2'b10;tick;
        @(negedge clk);ready=2'b11;tick;
        @(negedge clk);valid=4'b1000;ready=0;tick;
        tick;
        @(negedge clk);flush=1;choice=1;tick;
        @(negedge clk);flush=0;ready=2'b11;tick;
        @(negedge clk);valid=0;choice=0;saved_tag=0;tick;
        @(negedge clk);choice=1;tick;
        @(negedge clk);reset=1;tick;
        @(negedge clk);reset=0;valid=0;tick;
        assert(edges>=12 && blocked_edges>=2 && high_tag_holds>=1 && filtered_edges>=1);
        $display("PASS: finite direct candidate protocol edges=%0d held_lanes=%0d high_full_tag=%0d filtered=%0d",
                 edges,blocked_edges,high_tag_holds,filtered_edges);
        done=1;
    end
endmodule
