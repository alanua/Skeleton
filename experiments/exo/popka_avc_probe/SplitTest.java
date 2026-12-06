package com.popka.display;
import java.nio.file.Files;
import java.nio.file.Paths;
public final class SplitTest {
 public static void main(String[] args) throws Exception {
   byte[] b=Files.readAllBytes(Paths.get(args[0]));
   java.util.ArrayList<int[]> parts=TestPlayer.split(b,true);
   if(parts.size()!=90) throw new AssertionError("access units="+parts.size());
   int end=0;
   for(int[] p:parts) {
     if(p[0]!=end||p[1]<=0||p[1]>4194304) throw new AssertionError("invalid span");
     end=p[0]+p[1];
   }
   if(end!=b.length) throw new AssertionError("sample not fully covered");
   System.out.println("PASS: 90 valid contiguous AVC access units");
 }
}