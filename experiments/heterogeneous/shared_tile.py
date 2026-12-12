"""Render the optional experimental tile variant, leaving the main CPU untouched."""
from pathlib import Path
from build_model import ROOT,HERE

def once(s,old,new):
    if s.count(old)!=1:raise ValueError("Unrecognized RTL integration point: "+old)
    return s.replace(old,new)

def shared_core():
    s=(ROOT/"rtl/cpu_core.v").read_text()
    s=once(s,"wire mmio_exit_request =","wire het_uc_busy;\n    wire mmio_exit_request =")
    s=once(s,".signal_i(mmio_exit_request),.views_o(mmio_exit_views)",".signal_i(mmio_exit_request && !het_uc_busy),.views_o(mmio_exit_views)")
    s=once(s,"memory_dreq_valid && !mmio_exit_views[0]","memory_dreq_valid && !mmio_exit_request")
    s=once(s,"dcache_req_mmio_class) : mmio_exit_views[1]","dcache_req_mmio_class) : mmio_exit_request")
    s=once(s,"mmio_ready_class ? mmio_capacity_ready :", "mmio_ready_class ? (mmio_capacity_ready && !het_uc_busy) :")
    s=once(s,"MMIO_WRITE_CAPACITY_READY!=0 && mmio_exit_request)", "MMIO_WRITE_CAPACITY_READY!=0 && mmio_exit_request && !het_uc_busy)")
    s=once(s,"if (mmio_exit_request && mem_d_req_ready)", "if (mmio_exit_request && !het_uc_busy && mem_d_req_ready)")
    s=once(s,"end else begin : g_uncached_memory","end else begin : g_uncached_memory\n    assign het_uc_busy=1'b0;")
    begin=s.index("    begin : g_nonblocking_dcache")
    a=s.index("    rv32_dcache_nonblocking #(",begin); b=s.index("\n    );",a)
    block=s[a:b]
    ports={
      "dcache_req_valid_i":"normal_memory_dreq_valid && !is_uc","dcache_req_ready_o":"p_req_ready",
      "dcache_resp_valid_o":"p_load","dcache_resp_lsq_tag_o":"p_tag","dcache_resp_query_valid_o":"p_qvalid",
      "dcache_resp_query_tags_o":"p_qtag","dcache_resp_addr_o":"p_addr","dcache_resp_line_data_o":"p_line",
      "dcache_resp_word_data_o":"p_word","dcache_resp_line_valid_o":"p_lvalid","dcache_resp_error_o":"p_lerr",
      "dcache_store_ack_valid_o":"p_ack","dcache_store_ack_lsq_tag_o":"p_atag","dcache_store_ack_query_tag_o":"p_aquery",
      "dcache_store_ack_error_o":"p_aerr","mem_req_valid_o":"p_mv","mem_req_ready_i":"dc_mem_req_ready && !choose_uc",
      "mem_req_write_o":"p_mwrite","mem_req_line_addr_o":"p_ma","mem_req_wdata_o":"p_md","mem_req_wmask_o":"p_mm",
      "mem_req_id_o":"p_mid","mem_resp_valid_i":"dc_mem_resp_valid && !uc_selected_response","mem_resp_ready_o":"p_mready"
    }
    import re
    for key,v in ports.items():
        block,n=re.subn(r"\."+key+r"\([^()]*\)",lambda m:"."+key+"("+v+")",block)
        if n!=1:raise ValueError(key)
    return s[:a]+(HERE/"uncached_aperture.vh").read_text()+"\n"+block+s[b:]
