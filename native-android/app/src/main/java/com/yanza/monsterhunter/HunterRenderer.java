package com.yanza.monsterhunter;

import android.content.res.AssetManager;
import android.opengl.GLES20;
import android.opengl.GLSurfaceView;
import android.opengl.Matrix;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.List;

import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

/** First native preview: static MBAC-exported mesh rendered with GLES 2.0. */
final class HunterRenderer implements GLSurfaceView.Renderer {
    static final int LEFT=1, RIGHT=2, UP=3, DOWN=4, CONFIRM=5, SOFT_LEFT=6, SOFT_RIGHT=7, BACK=8;
    private static final String VERTEX =
        "uniform mat4 uMvp; attribute vec3 aPosition; attribute vec3 aNormal;" +
        "varying float vLight; void main(){ gl_Position=uMvp*vec4(aPosition,1.0);" +
        "vLight=0.30+0.70*max(dot(normalize(aNormal),normalize(vec3(0.3,0.7,0.6))),0.0); }";
    private static final String FRAGMENT =
        "precision mediump float; varying float vLight;" +
        "void main(){ gl_FragColor=vec4(vec3(0.62,0.72,0.86)*vLight,1.0); }";

    private final AssetManager assets;
    private FloatBuffer vertices;
    private int vertexCount;
    private int program;
    private int positionHandle, normalHandle, mvpHandle;
    private float yaw=18f, pitch=8f, zoom=2.7f;
    private boolean autoRotate=false;
    private final float[] projection=new float[16], view=new float[16], model=new float[16];
    private final float[] vp=new float[16], mvp=new float[16];

    HunterRenderer(AssetManager assets) { this.assets=assets; }

    synchronized void key(int key, boolean down) {
        if (!down) return;
        if (key==LEFT) yaw-=7f;
        else if (key==RIGHT) yaw+=7f;
        else if (key==UP) pitch=Math.min(70f,pitch+5f);
        else if (key==DOWN) pitch=Math.max(-70f,pitch-5f);
        else if (key==CONFIRM) autoRotate=!autoRotate;
        else if (key==SOFT_LEFT) zoom=Math.max(1.2f,zoom-0.2f);
        else if (key==SOFT_RIGHT) zoom=Math.min(7f,zoom+0.2f);
        else if (key==BACK) { yaw=18f; pitch=8f; zoom=2.7f; autoRotate=false; }
    }

    @Override public void onSurfaceCreated(GL10 gl, EGLConfig config) {
        GLES20.glClearColor(0.035f,0.045f,0.065f,1f);
        GLES20.glEnable(GLES20.GL_DEPTH_TEST);
        program=linkProgram(VERTEX,FRAGMENT);
        positionHandle=GLES20.glGetAttribLocation(program,"aPosition");
        normalHandle=GLES20.glGetAttribLocation(program,"aNormal");
        mvpHandle=GLES20.glGetUniformLocation(program,"uMvp");
        loadObj("player.obj");
    }

    private void loadObj(String name) {
        List<float[]> points=new ArrayList<float[]>();
        List<Float> expanded=new ArrayList<Float>();
        try {
            BufferedReader in=new BufferedReader(new InputStreamReader(assets.open(name),"UTF-8"));
            String line;
            while ((line=in.readLine())!=null) {
                line=line.trim();
                if (line.startsWith("v ")) {
                    String[] p=line.split("\\s+");
                    points.add(new float[]{Float.parseFloat(p[1]),Float.parseFloat(p[2]),Float.parseFloat(p[3])});
                } else if (line.startsWith("f ")) {
                    String[] refs=line.substring(2).trim().split("\\s+");
                    int[] indices=new int[refs.length];
                    for(int i=0;i<refs.length;i++) indices[i]=Integer.parseInt(refs[i].split("/")[0])-1;
                    for(int i=1;i<indices.length-1;i++) {
                        float[] a=points.get(indices[0]), b=points.get(indices[i]), c=points.get(indices[i+1]);
                        float abx=b[0]-a[0], aby=b[1]-a[1], abz=b[2]-a[2];
                        float acx=c[0]-a[0], acy=c[1]-a[1], acz=c[2]-a[2];
                        float nx=aby*acz-abz*acy, ny=abz*acx-abx*acz, nz=abx*acy-aby*acx;
                        float len=(float)Math.sqrt(nx*nx+ny*ny+nz*nz);
                        if(len>0f){nx/=len;ny/=len;nz/=len;}
                        addVertex(expanded,a,nx,ny,nz); addVertex(expanded,b,nx,ny,nz); addVertex(expanded,c,nx,ny,nz);
                    }
                }
            }
            in.close();
        } catch(Exception e) { expanded.clear(); }
        vertexCount=expanded.size()/6;
        float[] data=new float[expanded.size()];
        for(int i=0;i<data.length;i++) data[i]=expanded.get(i);
        vertices=ByteBuffer.allocateDirect(data.length*4).order(ByteOrder.nativeOrder()).asFloatBuffer();
        vertices.put(data).position(0);
        // Center and scale the imported source model to a stable preview size.
        if(!points.isEmpty()) {
            float minX=Float.MAX_VALUE,minY=Float.MAX_VALUE,minZ=Float.MAX_VALUE;
            float maxX=-Float.MAX_VALUE,maxY=-Float.MAX_VALUE,maxZ=-Float.MAX_VALUE;
            for(float[] p:points){minX=Math.min(minX,p[0]);minY=Math.min(minY,p[1]);minZ=Math.min(minZ,p[2]);maxX=Math.max(maxX,p[0]);maxY=Math.max(maxY,p[1]);maxZ=Math.max(maxZ,p[2]);}
            float cx=(minX+maxX)*0.5f, cy=(minY+maxY)*0.5f, cz=(minZ+maxZ)*0.5f;
            float extent=Math.max(maxX-minX,Math.max(maxY-minY,maxZ-minZ));
            float scale=extent>0f?1.7f/extent:1f;
            float[] normalized=new float[data.length];
            for(int i=0;i<vertexCount;i++){
                int k=i*6;
                normalized[k]=(data[k]-cx)*scale; normalized[k+1]=(data[k+1]-cy)*scale; normalized[k+2]=(data[k+2]-cz)*scale;
                normalized[k+3]=data[k+3]; normalized[k+4]=data[k+4]; normalized[k+5]=data[k+5];
            }
            vertices.clear(); vertices.put(normalized).position(0);
        }
    }

    private static void addVertex(List<Float> out,float[] p,float nx,float ny,float nz){
        out.add(p[0]);out.add(p[1]);out.add(p[2]);out.add(nx);out.add(ny);out.add(nz);
    }

    @Override public void onSurfaceChanged(GL10 gl,int width,int height){
        GLES20.glViewport(0,0,width,height);
        float ratio=(float)width/(float)Math.max(1,height);
        Matrix.frustumM(projection,0,-ratio,ratio,-1,1,1,20);
    }

    @Override public void onDrawFrame(GL10 gl){
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT|GLES20.GL_DEPTH_BUFFER_BIT);
        if(vertices==null||vertexCount==0||program==0)return;
        if(autoRotate)yaw+=0.45f;
        Matrix.setLookAtM(view,0,0,0,zoom,0,0,0,0,1,0);
        Matrix.setIdentityM(model,0);
        Matrix.rotateM(model,0,pitch,1,0,0);
        Matrix.rotateM(model,0,yaw,0,1,0);
        Matrix.multiplyMM(vp,0,projection,0,view,0);
        Matrix.multiplyMM(mvp,0,vp,0,model,0);
        GLES20.glUseProgram(program);
        GLES20.glUniformMatrix4fv(mvpHandle,1,false,mvp,0);
        vertices.position(0);
        GLES20.glEnableVertexAttribArray(positionHandle);
        GLES20.glVertexAttribPointer(positionHandle,3,GLES20.GL_FLOAT,false,24,vertices);
        vertices.position(3);
        GLES20.glEnableVertexAttribArray(normalHandle);
        GLES20.glVertexAttribPointer(normalHandle,3,GLES20.GL_FLOAT,false,24,vertices);
        GLES20.glDrawArrays(GLES20.GL_TRIANGLES,0,vertexCount);
        GLES20.glDisableVertexAttribArray(positionHandle);
        GLES20.glDisableVertexAttribArray(normalHandle);
    }

    private static int compile(int type,String source){
        int shader=GLES20.glCreateShader(type); GLES20.glShaderSource(shader,source); GLES20.glCompileShader(shader);
        int[] ok=new int[1]; GLES20.glGetShaderiv(shader,GLES20.GL_COMPILE_STATUS,ok,0);
        if(ok[0]==0){String log=GLES20.glGetShaderInfoLog(shader);GLES20.glDeleteShader(shader);throw new IllegalStateException(log);}
        return shader;
    }
    private static int linkProgram(String vs,String fs){
        int v=compile(GLES20.GL_VERTEX_SHADER,vs), f=compile(GLES20.GL_FRAGMENT_SHADER,fs);
        int p=GLES20.glCreateProgram();GLES20.glAttachShader(p,v);GLES20.glAttachShader(p,f);GLES20.glLinkProgram(p);
        int[] ok=new int[1];GLES20.glGetProgramiv(p,GLES20.GL_LINK_STATUS,ok,0);
        if(ok[0]==0)throw new IllegalStateException(GLES20.glGetProgramInfoLog(p));
        GLES20.glDeleteShader(v);GLES20.glDeleteShader(f);return p;
    }
}
