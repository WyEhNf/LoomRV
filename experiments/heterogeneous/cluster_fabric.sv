// AXI4-Lite N masters -> one memory port. The cores can have many reads in
// flight. R and B ownership are carried in separate in-order FIFOs. No cache
// data or result is fabricated by the interconnect.
module cluster_fabric #(
    parameter integer N=2, J=5, D=32, PROTECT_FG=0,
    parameter integer IW=(N<=1)?1:$clog2(N), PW=$clog2(D)
)(
    input wire clock,reset,
    input wire [N-1:0] enable,foreground,
    input wire [N*J-1:0] job,
    input wire [N-1:0] arv,awv,wv,rr,br,
    input wire [N*32-1:0] ara,awa,wd,
    input wire [N*4-1:0] ws,
    output reg [N-1:0] arr,awr,wr,rv,bv,
    output wire [N*32-1:0] rd,
    output wire [N*2-1:0] rp,bp,
    output wire [N-1:0] drained,
    output reg [N-1:0] exit_issue,exit_ack,
    output wire [31:0] araddr,awaddr,wdata,
    output wire [3:0] wstrb,
    output wire arvalid,awvalid,wvalid,rready,bready,
    input wire arready,awready,wready,rvalid,bvalid,
    input wire [31:0] rdata,
    input wire [1:0] rresp,bresp
);
    function automatic [31:0] physical(input [31:0] a,input [J-1:0] image);
        if(a==32'h80000000) physical=32'h80000000|({{(32-J){1'b0}},image}<<2);
        else if(a[31:20]==0) physical=({{(32-J){1'b0}},image}<<20)|{12'b0,a[19:0]};
        // Reserved shared region. Ordinary private binaries use only low addresses.
        else if(a[31:24]==8'h40) physical=a;
        else physical=32'hff000000|{12'b0,a[19:0]};
    endfunction
    function automatic [IW-1:0] next_core(input [IW-1:0] i);
        next_core=(i==IW'(N-1)) ? {IW{1'b0}} : i+1'b1;
    endfunction
    function automatic [IW-1:0] select_core(input [N-1:0] requests,input [IW-1:0] first);
        integer k,ix;
        begin
            select_core=0;
            for(k=N-1;k>=0;k=k-1) begin
                ix=int'(unsigned'(first))+k;
                if(ix>=N) ix=ix-N;
                if(requests[ix]) select_core=IW'(ix);
            end
        end
    endfunction
    reg [IW-1:0] rnext,wnext,rheld,wheld;
    reg rlock,wlock,awn,wn,saved_exit;
    reg [IW-1:0] r_owner[0:D-1], b_owner[0:D-1];
    reg b_exit[0:D-1];
    reg [PW-1:0] rh,rt,bh,bt;
    reg [PW:0] rc,bc;
    wire [N-1:0] rq=arv&enable,wq=(awv|wv)&enable;
    wire [N-1:0] rset=(PROTECT_FG && |(rq&foreground))?(rq&foreground):rq;
    wire [N-1:0] wset=(PROTECT_FG && |(wq&foreground))?(wq&foreground):wq;
    wire [IW-1:0] ri=rlock?rheld:select_core(rset,rnext);
    wire [IW-1:0] wi=wlock?wheld:select_core(wset,wnext);
    wire rgrant=!reset && rc<D && (rlock||(|rset));
    wire wgrant=!reset && bc<D && (wlock||(|wset));
    assign arvalid=rgrant&&arv[ri];
    assign awvalid=wgrant&&!awn&&awv[wi];
    assign wvalid=wgrant&&!wn&&wv[wi];
    assign araddr=physical(ara[ri*32+:32],job[ri*J+:J]);
    assign awaddr=physical(awa[wi*32+:32],job[wi*J+:J]);
    assign wdata=wd[wi*32+:32];
    assign wstrb=ws[wi*4+:4];
    wire ar_fire=arvalid&&arready, aw_fire=awvalid&&awready, w_fire=wvalid&&wready;
    wire w_pair=wgrant&&(awn||aw_fire)&&(wn||w_fire);
    wire exit_pair=awn?saved_exit:(awa[wi*32+:32]==32'h80000000);
    wire [IW-1:0] ro=r_owner[rh],bo=b_owner[bh];
    assign rready=!reset&&(rc!=0)&&rr[ro];
    assign bready=!reset&&(bc!=0)&&br[bo];
    wire r_pop=rready&&rvalid,b_pop=bready&&bvalid;
    assign rd={N{rdata}}; assign rp={N{rresp}}; assign bp={N{bresp}};
    always @* begin
        arr=0; awr=0; wr=0; rv=0; bv=0; exit_issue=0; exit_ack=0;
        if(rgrant) arr[ri]=arready;
        if(wgrant) begin awr[wi]=awready&&!awn; wr[wi]=wready&&!wn; end
        if(!reset&&rc!=0) rv[ro]=rvalid;
        if(!reset&&bc!=0) bv[bo]=bvalid;
        if(w_pair&&exit_pair) exit_issue[wi]=1;
        if(b_pop&&b_exit[bh]) exit_ack[bo]=1;
    end
    for(genvar c=0;c<N;c=c+1) begin: g_drained
        reg [PW:0] reads,writes;
        wire ra=ar_fire&&ri==IW'(c),rs=r_pop&&ro==IW'(c);
        wire wa=w_pair&&wi==IW'(c),wb=b_pop&&bo==IW'(c);
        assign drained[c]=(reads==0)&&(writes==0)&&!(rlock&&rheld==IW'(c))&&!(wlock&&wheld==IW'(c));
        always @(posedge clock) begin
            if(reset) begin reads<=0; writes<=0; end
            else begin reads<=reads+ra-rs; writes<=writes+wa-wb; end
        end
    end
    always @(posedge clock) begin
        if(reset) begin
            rh<=0; rt<=0; bh<=0; bt<=0; rc<=0; bc<=0; rnext<=0; wnext<=0;
            rheld<=0; wheld<=0; rlock<=0; wlock<=0; awn<=0; wn<=0; saved_exit<=0;
        end else begin
            if(ar_fire) begin r_owner[rt]<=ri; rt<=rt+1'b1; rnext<=next_core(ri); rlock<=0; end
            else if(arvalid) begin rlock<=1; rheld<=ri; end
            if(r_pop) rh<=rh+1'b1;
            rc<=rc+ar_fire-r_pop;
            if(w_pair) begin
                b_owner[bt]<=wi; b_exit[bt]<=exit_pair; bt<=bt+1'b1;
                wnext<=next_core(wi); wlock<=0; awn<=0; wn<=0;
            end else if(wgrant) begin
                wlock<=1; wheld<=wi;
                if(aw_fire) begin awn<=1; saved_exit<=(awa[wi*32+:32]==32'h80000000); end
                if(w_fire) wn<=1;
            end
            if(b_pop) bh<=bh+1'b1;
            bc<=bc+w_pair-b_pop;
        end
    end
endmodule
