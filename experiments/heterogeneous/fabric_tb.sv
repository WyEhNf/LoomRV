// Three autonomous AXI drivers and a slave scoreboard. Small FIFOs make wrap,
// full queues and simultaneous pops/pushes frequent. No processor model needed.
module fabric_tb #(parameter PRIORITY=0);
  localparam N=3,J=5,D=4;
  reg clock=0,reset=1; always #5 clock=~clock;
  reg [N-1:0] enable=7,foreground=4,arv=0,awv=0,wv=0,rr=0,br=0;
  reg [N*J-1:0] job;
  reg [N*32-1:0] ara,awa,wd; reg [N*4-1:0] ws;
  wire [N-1:0] arr,awr,wr,rv,bv,drained,exit_issue,exit_ack;
  wire [N*32-1:0] rd;wire [N*2-1:0] rp,bp;
  wire [31:0] araddr,awaddr,wdata;wire [3:0] wstrb;
  wire arvalid,awvalid,wvalid,rready,bready;
  reg arready,awready,wready,rvalid=0,bvalid=0;
  reg [31:0] rdata;reg [1:0] rresp,bresp;
  cluster_fabric #(.N(N),.J(J),.D(D),.PROTECT_FG(PRIORITY)) dut(.*);
  integer nr[0:N-1],na[0:N-1],nw[0:N-1];
  integer ra[0:8191],ao[0:8191],wo[0:8191],aseq[0:8191],wseq[0:8191],ex[0:8191];
  integer rh=0,rt=0,at=0,wt=0,pairs=0,bh=0,k,c,ar_c,aw_c,w_c,ea,eb;
  integer both=0,w_first=0,a_first=0,rf=0,bf=0,ackcount=0;
  reg [31:0] g=32'h78b7a623,keep_ar,keep_aw,keep_w;
  reg har=0,haw=0,hw=0,prior_r=0,prior_b=0;
  function [31:0] local_addr(input integer i,input integer seq);local_addr=(i<<14)+(seq<<2);endfunction
  function [31:0] translated(input [31:0] a,input integer core);
    translated=(a==32'h80000000) ? 32'h80000000+4*(core+1) : ((core+1)<<20)|a;
  endfunction
  initial begin
    for(c=0;c<N;c=c+1)begin nr[c]=0;na[c]=0;nw[c]=0;job[c*J+:J]=c+1;end
    repeat(3) @(posedge clock); @(negedge clock); reset=0;
    for(k=0;k<3200;k=k+1)begin
      g=g^(g<<13);g=g^(g>>17);g=g^(g<<5);
      if(k==3000)begin // Stop each producer only after both halves of any started write.
        foreground=0;
      end
      for(c=0;c<N;c=c+1)begin
        if(!arv[c])arv[c]=(k<3000)&&(k<80||g[c]);
        if(!awv[c])awv[c]=(k<3000||na[c]<nw[c]||(wv[c]&&na[c]==nw[c]))&&(k<80||g[3+c]||k>=3000);
        if(!wv[c])wv[c]=(k<3000||nw[c]<na[c]||(awv[c]&&na[c]==nw[c]))&&(k<80||g[6+c]||k>=3000);
        ara[c*32+:32]=local_addr(c,nr[c]);awa[c*32+:32]=na[c]%7==3?32'h80000000:local_addr(c,na[c]);
        wd[c*32+:32]=((c+1)<<24)|nw[c];ws[c*4+:4]=(nw[c]%15)+1;
      end
      rr=(k<80||k>=3000)?7:g[11:9];br=(k<80||k>=3000)?7:g[14:12];
      arready=(k<80||k>=3000||g[15]);awready=(k<80||k>=3000||g[16]);wready=(k<80||k>=3000||g[17]);
      if(k>=80&&k<3000)foreground=g[23:21];
      rvalid=(rh<rt)&&(prior_r||k<80||k>=3000||g[18]);
      bvalid=(bh<pairs)&&(prior_b||k<80||k>=3000||g[19]);
      rdata=32'ha0000000+rh;rresp=rh%4;bresp=bh%4;
      #1;
      if(har&&(!arvalid||araddr!=keep_ar))$fatal(1,"AR changed under stall");
      if(haw&&(!awvalid||awaddr!=keep_aw))$fatal(1,"AW changed under stall");
      if(hw&&(!wvalid||wdata!=keep_w))$fatal(1,"W changed under stall");
      har=arvalid&&!arready;haw=awvalid&&!awready;hw=wvalid&&!wready;
      keep_ar=araddr;keep_aw=awaddr;keep_w=wdata;
      ar_c=-1;aw_c=-1;w_c=-1;ea=0;eb=0;
      for(c=0;c<N;c=c+1)begin
        if(arv[c]&&arr[c])begin if(ar_c!=-1)$fatal(1,"double AR");ar_c=c;end
        if(awv[c]&&awr[c])begin if(aw_c!=-1)$fatal(1,"double AW");aw_c=c;end
        if(wv[c]&&wr[c])begin if(w_c!=-1)$fatal(1,"double W");w_c=c;end
      end
      if((arvalid&&arready)!=(ar_c>=0)||(awvalid&&awready)!=(aw_c>=0)||(wvalid&&wready)!=(w_c>=0))$fatal(1,"handshake mismatch");
      if(rv!==(rvalid?(1<<ra[rh]):0)||bv!==(bvalid?(1<<ao[bh]):0))$fatal(1,"response owner");
      if((rh<rt)&&(rready!==rr[ra[rh]]))$fatal(1,"read ready");
      if((bh<pairs)&&(bready!==br[ao[bh]]))$fatal(1,"write ready");
      prior_r=rvalid&&!rready;prior_b=bvalid&&!bready;
      if(rvalid&&rready)begin
        if(rd[ra[rh]*32+:32]!==rdata||rp[ra[rh]*2+:2]!==rresp)$fatal(1,"read data/response");
        rh=rh+1;
      end
      if(bvalid&&bready)begin
        if(bp[ao[bh]*2+:2]!==bresp)$fatal(1,"write response");
        if(ex[bh])begin eb=1<<ao[bh];ackcount=ackcount+1;end
        bh=bh+1;
      end
      if(ar_c>=0)begin
        if(araddr!==translated(ara[ar_c*32+:32],ar_c))$fatal(1,"read address translation");
        if(k<80&&ar_c!=(PRIORITY?2:rt%N))$fatal(1,"read fairness/priority");
        ra[rt]=ar_c;rt=rt+1;nr[ar_c]=nr[ar_c]+1;
      end
      if(aw_c>=0)begin
        if(awaddr!==translated(awa[aw_c*32+:32],aw_c))$fatal(1,"write address translation");
        if(k<80&&aw_c!=(PRIORITY?2:at%N))$fatal(1,"write fairness/priority");
        ao[at]=aw_c;aseq[at]=na[aw_c];ex[at]=na[aw_c]%7==3;at=at+1;na[aw_c]=na[aw_c]+1;
      end
      if(w_c>=0)begin
        if(wdata!==(((w_c+1)<<24)|nw[w_c])||wstrb!=(nw[w_c]%15)+1)$fatal(1,"write data");
        wo[wt]=w_c;wseq[wt]=nw[w_c];wt=wt+1;nw[w_c]=nw[w_c]+1;
      end
      if(pairs<at&&pairs<wt)begin
        if(wo[pairs]!=ao[pairs]||wseq[pairs]!=aseq[pairs])$fatal(1,"crossed write halves");
        if(ex[pairs])ea=1<<ao[pairs];pairs=pairs+1;
      end
      if(exit_issue!==ea[N-1:0]||exit_ack!==eb[N-1:0])$fatal(1,"exit pulse ownership");
      if(at>wt)a_first=a_first+1;if(wt>at)w_first=w_first+1;
      if(rt-rh==D)rf=rf+1;if(pairs-bh==D)bf=bf+1;
      if(ar_c>=0&&rvalid&&rready)both=both+1;
      if(rt-rh>D||pairs-bh>D)$fatal(1,"owner FIFO overflow");
      @(posedge clock);@(negedge clock);
      if(ar_c>=0)arv[ar_c]=0;if(aw_c>=0)awv[aw_c]=0;if(w_c>=0)wv[w_c]=0;
    end
    if(rh!=rt||bh!=pairs||at!=wt||drained!==7||rf<10||bf<10||both<10||a_first<10||w_first<10||ackcount<10)$fatal(1,"insufficient coverage or outstanding traffic");
    $display("PASS priority=%0d cycles=3200 reads=%0d writes=%0d exits=%0d read_full=%0d write_full=%0d aw_first=%0d w_first=%0d",PRIORITY,rt,pairs,ackcount,rf,bf,a_first,w_first);
    $finish;
  end
endmodule
