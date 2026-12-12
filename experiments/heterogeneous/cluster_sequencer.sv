// Load a finite job list before start. Each job owns a distinct memory window.
// Reusing a core requires draining its accepted AXI transactions and resetting
// the tile for five edges. No host scheduling occurs during execution.
module cluster_sequencer #(parameter integer N=2,J=5,IW=(N<=1)?1:$clog2(N))(
    input wire clock,reset,start,
    input wire cfg_valid,cfg_head,cfg_has_next,
    input wire [IW-1:0] cfg_core,
    input wire [J-1:0] cfg_job,cfg_next,front_job,
    input wire [N-1:0] exit_issue,exit_ack,drained,
    output wire [N-1:0] tile_reset,enable,foreground,
    output wire [N*J-1:0] job,
    output wire finished
);
    reg [J:0] successor[0:(1<<J)-1];
    reg [N-1:0] started_mask;
    reg [J-1:0] head[0:N-1];
    reg [J-1:0] fg;
    reg started;
    localparam [2:0] PARK=0,RUN=1,CLOSE=2,DRAIN=3,RESTART=4;
    wire [N-1:0] terminal;
    assign finished=started && (&terminal);
    always @(posedge clock) begin
        if(reset) begin started_mask<=0; started<=0; fg<=0; end
        else if(!started) begin
            if(cfg_valid) begin
                successor[cfg_job]<={cfg_has_next,cfg_next};
                if(cfg_head) begin started_mask[cfg_core]<=1; head[cfg_core]<=cfg_job; end
            end
            if(start) begin started<=1; fg<=front_job; end
        end
    end
    for(genvar c=0;c<N;c=c+1) begin: g
        reg [2:0] state,delay_count;
        reg [J-1:0] current;
        wire [J:0] after_job=successor[current];
        assign job[c*J+:J]=current;
        assign tile_reset[c]=reset || state==PARK || state==RESTART;
        assign enable[c]=state==RUN;
        assign foreground[c]=current==fg && (state==RUN||state==CLOSE);
        assign terminal[c]=state==PARK;
        always @(posedge clock) begin
            if(reset) begin current<=0; state<=PARK; delay_count<=0; end
            else case(state)
                PARK: if(start&&!started&&started_mask[c]) begin current<=head[c]; state<=RUN; end
                RUN: if(exit_issue[c]) state<=CLOSE;
                CLOSE: if(exit_ack[c]) state<=DRAIN;
                DRAIN: if(drained[c]) begin
                    if(after_job[J]) begin current<=after_job[J-1:0]; state<=RESTART; delay_count<=4; end
                    else state<=PARK;
                end
                RESTART: if(delay_count==0) state<=RUN; else delay_count<=delay_count-1'b1;
                default: state<=PARK;
            endcase
        end
    end
endmodule
