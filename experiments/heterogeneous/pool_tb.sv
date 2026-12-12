// Model job execution only; the DUT itself chooses every job and controls reset.
module pool_tb #(parameter N=5,COUNT=32,DYNAMIC=1);
  localparam IW=N<=1?1:$clog2(N);
  reg clock=0,reset=1,start=0,cfg_valid=0,cfg_head=0,cfg_has_next=0,dyn_mode=DYNAMIC;
  reg [IW-1:0] cfg_core;reg [4:0] cfg_job,cfg_next,front_job=1;
  reg [N-1:0] exit_issue=0,exit_ack=0,drained=0;wire [N-1:0] tile_reset,enable,foreground;
  wire [5*N-1:0] job;wire finished;
  cluster_sequencer #(.N(N)) dut(.*);
  always #5 clock=~clock;
  integer current[0:N-1],timer[0:N-1],stage[0:N-1],release_at[0:N-1],last_end[0:N-1];
  integer launches[0:N-1],acknowledged[0:31],assigned[0:31];
  integer i,cy,c,j,seen=0,done=0,tied=0,reset_low=0,readycount;
  initial begin
    for(i=0;i<32;i=i+1)begin acknowledged[i]=0;assigned[i]=0;end
    for(c=0;c<N;c=c+1)begin stage[c]=0;last_end[c]=-100;launches[c]=0;current[c]=-1;timer[c]=0;release_at[c]=0;end
    repeat(3)@(posedge clock);@(negedge clock);reset=0;
    for(j=0;j<COUNT;j=j+1)begin
      cfg_valid=1;cfg_job=j;cfg_head=(j<N);cfg_core=j%N;cfg_has_next=(j+N<COUNT);cfg_next=j+N;
      @(posedge clock);@(negedge clock);
    end
    cfg_valid=0;start=1;@(posedge clock);@(negedge clock);start=0;
    for(cy=0;cy<1200&&!finished;cy=cy+1)begin
      exit_issue=0;exit_ack=0;drained=0;readycount=0;
      for(c=0;c<N;c=c+1)begin
        j=job[c*5+:5];
        if(enable[c]&&tile_reset[c])$fatal(1,"running core held in reset");
        if(enable[c]&&(foreground[c]!=(j==front_job)))$fatal(1,"wrong foreground owner");
        if(stage[c]==0&&enable[c])begin
          if(j>=COUNT||assigned[j])$fatal(1,"duplicate or invalid assignment");
          if(launches[c]==0&&j!=c)$fatal(1,"incorrect initial assignment");
          if(!DYNAMIC&&j%N!=c)$fatal(1,"wrong static owner");
          if(cy-last_end[c]<5)$fatal(1,"missing restart interval");
          assigned[j]=1;seen=seen+1;current[c]=j;launches[c]=launches[c]+1;
          timer[c]=(launches[c]==1)?3:2+(j%5);stage[c]=1;
        end
        case(stage[c])
          1:begin
            if(!enable[c]||j!=current[c])$fatal(1,"job lost while running");
            if(timer[c]==0)begin exit_issue[c]=1;stage[c]=2;timer[c]=1;end
            else timer[c]=timer[c]-1;
          end
          2:begin
            if(enable[c]||j!=current[c]||tile_reset[c])$fatal(1,"early reuse before exit response");
            if(timer[c]==0)begin exit_ack[c]=1;acknowledged[j]=acknowledged[j]+1;done=done+1;stage[c]=3;timer[c]=2;end
            else timer[c]=timer[c]-1;
          end
          3:begin
            if(timer[c]>0)begin
              if(j!=current[c]||tile_reset[c])$fatal(1,"switch before external traffic drained");
              timer[c]=timer[c]-1;
            end else begin
              drained[c]=1;readycount=readycount+1;
              if(tile_reset[c])begin last_end[c]=cy-1;stage[c]=0;end
            end
          end
        endcase
      end
      if(readycount>1)tied=tied+1;
      @(posedge clock);@(negedge clock);
    end
    if(!finished||seen!=COUNT||done!=COUNT||(|enable))$fatal(1,"incomplete batch");
    for(j=0;j<COUNT;j=j+1)if(assigned[j]!=1||acknowledged[j]!=1)$fatal(1,"job missing");
    if(N>1&&COUNT>=N&&tied==0)$fatal(1,"missing concurrent drain requests");
    $display("PASS dynamic=%0d cores=%0d jobs=%0d cycles=%0d concurrent_drains=%0d",DYNAMIC,N,COUNT,cy,tied);$finish;
  end
endmodule
