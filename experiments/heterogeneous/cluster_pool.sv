// Runtime-selectable static per-core lists or a global block pool. Every pool
// grant is made at a committed job boundary, at most once per clock. Job
// windows remain assigned to jobs across dynamic placement.
module cluster_sequencer #(parameter integer N=2,J=5,IW=(N<=1)?1:$clog2(N))(
    input wire clock,reset,start,cfg_valid,cfg_head,cfg_has_next,dyn_mode,
    input wire [IW-1:0] cfg_core,input wire [J-1:0] cfg_job,cfg_next,front_job,
    input wire [N-1:0] exit_issue,exit_ack,drained,
    output wire [N-1:0] tile_reset,enable,foreground,output wire [N*J-1:0] job,
    output wire finished
);
    reg [J:0] successor[0:(1<<J)-1];
    reg [N-1:0] started_mask;
    reg [J-1:0] head[0:N-1],fg;
    reg started,pool;
    reg [J:0] count,next_item;
    wire pending=(next_item<count);
    localparam [2:0] PARK=0,RUN=1,CLOSE=2,DRAIN=3,RESTART=4;
    wire [N-1:0] terminal,request;
    wire [N-1:0] grant=request & (~request+1'b1);
    assign finished=started && (&terminal);
    always @(posedge clock) begin
        if(reset) begin started_mask<=0;started<=0;fg<=0;count<=0;next_item<=0;pool<=0;end
        else if(!started) begin
            if(cfg_valid) begin
                successor[cfg_job]<={cfg_has_next,cfg_next};
                if(({1'b0,cfg_job}+1'b1)>count)count<={1'b0,cfg_job}+1'b1;
                if(cfg_head)begin started_mask[cfg_core]<=1;head[cfg_core]<=cfg_job;end
            end
            if(start)begin started<=1;fg<=front_job;pool<=dyn_mode;next_item<=(J+1)'(N);end
        end else if(pool&&pending&&(|grant))next_item<=next_item+1'b1;
    end
    for(genvar c=0;c<N;c=c+1)begin:g
        reg [2:0] state,delay_count;reg [J-1:0] current;
        wire [J:0] after_job=successor[current];
        assign request[c]=pool&&pending&&state==DRAIN&&drained[c];
        assign job[c*J+:J]=current;
        assign tile_reset[c]=reset||state==PARK||state==RESTART;
        assign enable[c]=state==RUN;
        assign foreground[c]=current==fg&&(state==RUN||state==CLOSE);
        assign terminal[c]=state==PARK;
        always @(posedge clock)begin
            if(reset)begin current<=0;state<=PARK;delay_count<=0;end
            else case(state)
                PARK: if(start&&!started&&started_mask[c])begin current<=head[c];state<=RUN;end
                RUN: if(exit_issue[c])state<=CLOSE;
                CLOSE: if(exit_ack[c])state<=DRAIN;
                DRAIN: if(drained[c])begin
                    if(pool)begin
                        if(grant[c])begin current<=next_item[J-1:0];state<=RESTART;delay_count<=4;end
                        else if(!pending)state<=PARK;
                    end else if(after_job[J])begin current<=after_job[J-1:0];state<=RESTART;delay_count<=4;end
                    else state<=PARK;
                end
                RESTART: if(delay_count==0)state<=RUN;else delay_count<=delay_count-1'b1;
                default:state<=PARK;
            endcase
        end
    end
endmodule
