// Instantiated inside the project's D-cache generate scope in the experimental
// tile. 0x08000000..0x08ffffff uses the same downstream AXI port as the cache.
// Shared loads have no side effects. LSQ slot/generation validation still
// governs delivery. Only retirement-authorized stores can reach this interface.
localparam [7:0] UC_ID=8'h7d;
wire is_uc=memory_dreq_addr[31:24]==8'h08;
reg [1:0] us;
localparam [1:0] U_IDLE=0,U_SEND=1,U_WAIT=2;
reg ust;
reg [31:0] uaddr;
reg [ROB_TAG_WIDTH-1:0] utag;
reg [127:0] uwdata;
reg [15:0] uwmask;
wire p_req_ready,p_load,p_ack,p_lvalid,p_lerr,p_aerr;
wire [31:0] p_addr,p_word,p_ma;
wire [127:0] p_line,p_md;
wire [ROB_TAG_WIDTH-1:0] p_tag,p_atag,p_aquery;
wire [1:0] p_qvalid;
wire [2*ROB_TAG_WIDTH-1:0] p_qtag;
wire p_mv,p_mwrite,p_mready;
wire [15:0] p_mm;
wire [7:0] p_mid;
reg mn_hold,mn_uc;
wire choose_uc=mn_hold?mn_uc:(!p_mv && us==U_SEND);
assign het_uc_busy=us!=U_IDLE;
assign normal_memory_dreq_ready=is_uc?(us==U_IDLE):p_req_ready;
wire capture_uc=normal_memory_dreq_valid && is_uc && us==U_IDLE;
assign dc_mem_req_valid=choose_uc?(us==U_SEND):p_mv;
assign dc_mem_req_write=choose_uc?ust:p_mwrite;
assign dc_mem_req_line_addr=choose_uc?{uaddr[31:4],4'b0}:p_ma;
assign dc_mem_req_wdata=choose_uc?uwdata:p_md;
assign dc_mem_req_wmask=choose_uc?uwmask:p_mm;
assign dc_mem_req_id=choose_uc?UC_ID:p_mid;
wire uc_selected_response=dc_mem_resp_id==UC_ID;
wire uc_response_ok=ust?!p_ack:(!p_load && dcache_resp_ready);
assign dc_mem_resp_ready=uc_selected_response?(us==U_WAIT && uc_response_ok):p_mready;
wire uc_load=us==U_WAIT&&dc_mem_resp_valid&&uc_selected_response&&!ust&&!p_load;
wire uc_ack=us==U_WAIT&&dc_mem_resp_valid&&uc_selected_response&&ust&&!p_ack;
assign dcache_resp_valid=p_load||uc_load;
assign dcache_resp_lsq_tag=uc_load?utag:p_tag;
assign dcache_resp_addr=uc_load?uaddr:p_addr;
assign dcache_resp_word=uc_load?32'(dc_mem_resp_data>>(8*uaddr[3:0])):p_word;
assign dcache_resp_line=uc_load?dc_mem_resp_data:p_line;
assign dcache_resp_line_valid=uc_load?!dc_mem_resp_error:p_lvalid;
assign dcache_resp_error=uc_load?dc_mem_resp_error:p_lerr;
assign dcache_resp_query_valid=uc_load?2'b01:p_qvalid;
assign dcache_resp_query_tags=uc_load?{{ROB_TAG_WIDTH{1'b0}},utag}:p_qtag;
assign cache_store_ack_valid=p_ack||uc_ack;
assign cache_store_ack_lsq_tag=uc_ack?utag:p_atag;
assign cache_store_ack_query_tag=uc_ack?utag:p_aquery;
assign cache_store_ack_error=uc_ack?dc_mem_resp_error:p_aerr;
always @(posedge clk) begin
    if(reset) begin us<=U_IDLE; mn_hold<=0; mn_uc<=0; end
    else begin
        if(dc_mem_req_valid&&!dc_mem_req_ready) begin mn_hold<=1; mn_uc<=choose_uc; end
        else mn_hold<=0;
        case(us)
            U_IDLE: if(capture_uc) begin
                us<=U_SEND; ust<=memory_dreq_store; uaddr<=memory_dreq_addr;
                utag<=memory_dreq_lsq_tag; uwdata<=memory_dreq_wdata;
                uwmask<=memory_dreq_store?memory_dreq_mask:16'b0;
            end
            U_SEND: if(choose_uc&&dc_mem_req_ready) us<=U_WAIT;
            U_WAIT: if(dc_mem_resp_valid&&uc_selected_response&&uc_response_ok) us<=U_IDLE;
            default: us<=U_IDLE;
        endcase
    end
end
